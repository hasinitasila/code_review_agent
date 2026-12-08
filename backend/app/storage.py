"""SQLite persistence for CodeReview Agent history and privacy settings."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import BACKEND_DIR, Settings
from app.schemas import (
    DeleteReviewResponse,
    HistorySettings,
    ReviewDetailRecord,
    ReviewListResponse,
    ReviewRequest,
    ReviewResult,
    ReviewSummaryRecord,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
DEFAULT_DB_RELATIVE_PATH = Path("data") / "reviews.db"

_DB_LOCK = threading.Lock()


def get_db_path(settings: Settings | None = None) -> Path:
    """Resolve the SQLite database path from REVIEW_DB_PATH or default backend/data/reviews.db."""
    raw = os.getenv("REVIEW_DB_PATH", "").strip()
    if not raw and settings is not None:
        raw = settings.review_db_path.strip()
    if raw:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = BACKEND_DIR / candidate
        return candidate
    return BACKEND_DIR / DEFAULT_DB_RELATIVE_PATH


def validate_review_id(review_id: str) -> str:
    """Validate that review_id is a valid UUID string and return canonical form."""
    try:
        parsed = uuid.UUID(str(review_id).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("Invalid review ID format; expected UUID.") from exc
    return str(parsed)


@contextmanager
def _connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER PRIMARY KEY
        )
        """
    )
    row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO schema_version (version) VALUES (?)",
            (SCHEMA_VERSION,),
        )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)
        """,
        ("store_code", "true"),
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reviews (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            filename TEXT NOT NULL,
            language TEXT NOT NULL,
            mode TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            code TEXT,
            stored_code INTEGER NOT NULL DEFAULT 1,
            result_json TEXT NOT NULL,
            trace_json TEXT,
            degraded INTEGER NOT NULL DEFAULT 0,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            model TEXT NOT NULL,
            provider TEXT NOT NULL,
            finding_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_reviews_created_at ON reviews(created_at DESC)"
    )


def init_db(db_path: Path | None = None) -> None:
    """Initialize SQLite schema and default settings."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)


def _read_store_code_setting(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?",
        ("store_code",),
    ).fetchone()
    if row is None:
        return True
    return str(row["value"]).lower() == "true"


def get_history_settings(db_path: Path | None = None) -> HistorySettings:
    """Return persisted privacy settings for review history."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            return HistorySettings(store_code=_read_store_code_setting(conn))


def update_history_settings(
    store_code: bool,
    db_path: Path | None = None,
) -> HistorySettings:
    """Persist privacy settings for review history."""
    val = "true" if store_code else "false"
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                ("store_code", val),
            )
            return HistorySettings(store_code=bool(store_code))


def _strip_fixed_code_from_result_dict(result_dict: dict[str, Any]) -> dict[str, Any]:
    cleaned = copy.deepcopy(result_dict)
    findings = cleaned.get("findings")
    if isinstance(findings, list):
        for item in findings:
            if isinstance(item, dict) and "fixed_code" in item:
                item["fixed_code"] = None
    return cleaned


def _strip_fixed_code_from_trace(trace_dicts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for evt in trace_dicts:
        item = copy.deepcopy(evt)
        data = item.get("data")
        if isinstance(data, dict):
            if "fixed_code" in data:
                data["fixed_code"] = None
            if isinstance(data.get("findings"), list):
                for finding in data["findings"]:
                    if isinstance(finding, dict) and "fixed_code" in finding:
                        finding["fixed_code"] = None
        cleaned.append(item)
    return cleaned


def save_review(
    *,
    request: ReviewRequest,
    result: ReviewResult | dict[str, Any],
    trace: list[Any] | None,
    model: str,
    provider: str,
    db_path: Path | None = None,
) -> ReviewSummaryRecord:
    """Persist a finished review (including degraded runs), honoring privacy settings."""
    result_dict = (
        result.model_dump() if isinstance(result, ReviewResult) else dict(result)
    )
    trace_dicts: list[dict[str, Any]] | None = None
    if trace is not None:
        trace_dicts = [
            evt.model_dump() if hasattr(evt, "model_dump") else dict(evt)
            for evt in trace
        ]

    code_hash = hashlib.sha256(request.code.encode("utf-8")).hexdigest()
    review_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    filename = (request.filename or "snippet.py").strip() or "snippet.py"
    language = (request.language or "python").strip() or "python"
    mode = request.mode or "code"

    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            store_code = _read_store_code_setting(conn)

            if store_code:
                stored_code_text: str | None = request.code
                final_result_dict = result_dict
                final_trace_dicts = trace_dicts
            else:
                stored_code_text = None
                final_result_dict = _strip_fixed_code_from_result_dict(result_dict)
                final_trace_dicts = (
                    _strip_fixed_code_from_trace(trace_dicts)
                    if trace_dicts is not None
                    else None
                )

            degraded = bool(final_result_dict.get("degraded", False))
            duration_ms = int(final_result_dict.get("duration_ms", 0) or 0)
            findings_list = final_result_dict.get("findings") or []
            finding_count = len(findings_list)
            counts_by_severity = dict(
                final_result_dict.get("counts_by_severity") or {}
            )

            conn.execute(
                """
                INSERT INTO reviews (
                    id, created_at, filename, language, mode,
                    code_hash, code, stored_code, result_json, trace_json,
                    degraded, duration_ms, model, provider, finding_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    created_at,
                    filename,
                    language,
                    mode,
                    code_hash,
                    stored_code_text,
                    1 if store_code else 0,
                    json.dumps(final_result_dict),
                    json.dumps(final_trace_dicts) if final_trace_dicts is not None else None,
                    1 if degraded else 0,
                    duration_ms,
                    model,
                    provider,
                    finding_count,
                ),
            )

    return ReviewSummaryRecord(
        id=review_id,
        created_at=created_at,
        filename=filename,
        language=language,
        mode=mode,
        code_hash=code_hash,
        stored_code=store_code,
        degraded=degraded,
        duration_ms=duration_ms,
        model=model,
        provider=provider,
        finding_count=finding_count,
        counts_by_severity=counts_by_severity,
    )


def list_reviews(
    *,
    limit: int = 20,
    offset: int = 0,
    q: str | None = None,
    degraded: bool | None = None,
    language: str | None = None,
    since: str | None = None,
    db_path: Path | None = None,
) -> ReviewListResponse:
    """Return paginated review summaries (newest first) without large payloads."""
    clamped_limit = max(1, min(100, int(limit)))
    safe_offset = max(0, int(offset))

    where_clauses: list[str] = ["1 = 1"]
    params: list[Any] = []

    if q and q.strip():
        where_clauses.append("filename LIKE ?")
        params.append(f"%{q.strip()}%")
    if degraded is not None:
        where_clauses.append("degraded = ?")
        params.append(1 if degraded else 0)
    if language and language.strip():
        where_clauses.append("language = ?")
        params.append(language.strip())
    if since and since.strip():
        where_clauses.append("created_at >= ?")
        params.append(since.strip())

    where_sql = " AND ".join(where_clauses)

    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM reviews WHERE {where_sql}",
                tuple(params),
            ).fetchone()
            total = int(total_row["cnt"]) if total_row else 0

            rows = conn.execute(
                f"""
                SELECT
                    id, created_at, filename, language, mode, code_hash,
                    stored_code, degraded, duration_ms, model, provider,
                    finding_count, result_json
                FROM reviews
                WHERE {where_sql}
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                tuple(params) + (clamped_limit, safe_offset),
            ).fetchall()

    items: list[ReviewSummaryRecord] = []
    for row in rows:
        counts_by_severity: dict[str, int] = {}
        try:
            parsed_result = json.loads(row["result_json"])
            counts_by_severity = dict(parsed_result.get("counts_by_severity") or {})
        except Exception:
            counts_by_severity = {}

        items.append(
            ReviewSummaryRecord(
                id=row["id"],
                created_at=row["created_at"],
                filename=row["filename"],
                language=row["language"],
                mode=row["mode"],
                code_hash=row["code_hash"],
                stored_code=bool(row["stored_code"]),
                degraded=bool(row["degraded"]),
                duration_ms=int(row["duration_ms"]),
                model=row["model"],
                provider=row["provider"],
                finding_count=int(row["finding_count"]),
                counts_by_severity=counts_by_severity,
            )
        )

    return ReviewListResponse(
        total=total,
        limit=clamped_limit,
        offset=safe_offset,
        items=items,
    )


def get_review(
    review_id: str,
    db_path: Path | None = None,
) -> ReviewDetailRecord | None:
    """Return full saved review detail by UUID, or None if not found."""
    valid_id = validate_review_id(review_id)

    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            row = conn.execute(
                """
                SELECT
                    id, created_at, filename, language, mode, code_hash,
                    code, stored_code, result_json, trace_json,
                    degraded, duration_ms, model, provider, finding_count
                FROM reviews
                WHERE id = ?
                """,
                (valid_id,),
            ).fetchone()

    if row is None:
        return None

    result_obj = ReviewResult.model_validate_json(row["result_json"])
    trace_obj = json.loads(row["trace_json"]) if row["trace_json"] else None

    return ReviewDetailRecord(
        id=row["id"],
        created_at=row["created_at"],
        filename=row["filename"],
        language=row["language"],
        mode=row["mode"],
        code_hash=row["code_hash"],
        stored_code=bool(row["stored_code"]),
        degraded=bool(row["degraded"]),
        duration_ms=int(row["duration_ms"]),
        model=row["model"],
        provider=row["provider"],
        finding_count=int(row["finding_count"]),
        counts_by_severity=dict(result_obj.counts_by_severity),
        code=row["code"],
        result=result_obj,
        trace=trace_obj,
    )


def delete_review(review_id: str, db_path: Path | None = None) -> bool:
    """Delete a single review by UUID. Returns True if a row was deleted."""
    valid_id = validate_review_id(review_id)
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            cursor = conn.execute(
                "DELETE FROM reviews WHERE id = ?",
                (valid_id,),
            )
            return cursor.rowcount > 0


def delete_all_reviews(db_path: Path | None = None) -> DeleteReviewResponse:
    """Delete all saved reviews and return deleted count."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            cursor = conn.execute("DELETE FROM reviews")
            return DeleteReviewResponse(deleted=max(0, int(cursor.rowcount)))
