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
    LLMCallMetricRecord,
    MetricsRunDetailResponse,
    MetricsRunListResponse,
    ReviewDetailRecord,
    ReviewListResponse,
    ReviewRequest,
    ReviewResult,
    ReviewRunMetricRecord,
    ReviewSummaryRecord,
    StatsSummaryResponse,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2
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


def _review_id_variants(review_id: str) -> tuple[str, str]:
    """Return (hyphenated_uuid, hex_uuid) for looking up either representation."""
    try:
        parsed = uuid.UUID(str(review_id).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("Invalid review ID format; expected UUID.") from exc
    return str(parsed), parsed.hex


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

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS review_runs (
            run_id TEXT PRIMARY KEY,
            started_at TEXT NOT NULL,
            filename TEXT NOT NULL,
            language TEXT NOT NULL,
            mode TEXT NOT NULL,
            model TEXT NOT NULL,
            status TEXT NOT NULL,
            degraded INTEGER NOT NULL DEFAULT 0,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            llm_calls INTEGER NOT NULL DEFAULT 0,
            chunks_total INTEGER NOT NULL DEFAULT 0,
            chunks_reviewed INTEGER NOT NULL DEFAULT 0,
            findings_candidates INTEGER NOT NULL DEFAULT 0,
            findings_retained INTEGER NOT NULL DEFAULT 0,
            findings_merged INTEGER NOT NULL DEFAULT 0,
            findings_rejected INTEGER NOT NULL DEFAULT 0,
            est_cost REAL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_review_runs_started_at ON review_runs(started_at DESC)"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS llm_calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            category TEXT,
            model TEXT NOT NULL,
            language TEXT NOT NULL,
            input_tokens INTEGER,
            output_tokens INTEGER,
            latency_ms INTEGER NOT NULL DEFAULT 0,
            success INTEGER NOT NULL DEFAULT 1,
            error_type TEXT,
            retry_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_llm_calls_run_id ON llm_calls(run_id)"
    )

    if row is not None and int(row["version"]) < SCHEMA_VERSION:
        conn.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION,))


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
    for key in ("findings", "uncertain_findings"):
        items = cleaned.get(key)
        if isinstance(items, list):
            for item in items:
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
    raw_run_id = result_dict.get("run_id")
    review_id = str(raw_run_id).strip() if raw_run_id else str(uuid.uuid4())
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
    dashed_id, hex_id = _review_id_variants(review_id)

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
                WHERE id IN (?, ?)
                """,
                (dashed_id, hex_id),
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
    """Delete a single review by UUID (and cascade-delete its metrics). Returns True if a row was deleted."""
    dashed_id, hex_id = _review_id_variants(review_id)
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            cursor = conn.execute(
                "DELETE FROM reviews WHERE id IN (?, ?)",
                (dashed_id, hex_id),
            )
            conn.execute(
                "DELETE FROM llm_calls WHERE run_id IN (?, ?)",
                (dashed_id, hex_id),
            )
            conn.execute(
                "DELETE FROM review_runs WHERE run_id IN (?, ?)",
                (dashed_id, hex_id),
            )
            return cursor.rowcount > 0


def delete_all_reviews(db_path: Path | None = None) -> DeleteReviewResponse:
    """Delete all saved reviews and cascade-delete all metrics."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            cursor = conn.execute("DELETE FROM reviews")
            conn.execute("DELETE FROM llm_calls")
            conn.execute("DELETE FROM review_runs")
            return DeleteReviewResponse(deleted=max(0, int(cursor.rowcount)))


def save_run_metrics(
    *,
    run_id: str,
    started_at: str,
    filename: str,
    language: str,
    mode: str,
    model: str,
    status: str,
    degraded: bool,
    duration_ms: int,
    llm_calls: int,
    chunks_total: int,
    chunks_reviewed: int,
    findings_candidates: int,
    findings_retained: int,
    findings_merged: int,
    findings_rejected: int,
    est_cost: float | None,
    call_records: list[dict[str, Any]],
    db_path: Path | None = None,
) -> None:
    """Persist review_runs summary row and llm_calls rows in a single transaction."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            conn.execute(
                """
                INSERT OR REPLACE INTO review_runs (
                    run_id, started_at, filename, language, mode, model,
                    status, degraded, duration_ms, llm_calls,
                    chunks_total, chunks_reviewed,
                    findings_candidates, findings_retained,
                    findings_merged, findings_rejected, est_cost
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    started_at,
                    filename,
                    language,
                    mode,
                    model,
                    status,
                    1 if degraded else 0,
                    int(duration_ms),
                    int(llm_calls),
                    int(chunks_total),
                    int(chunks_reviewed),
                    int(findings_candidates),
                    int(findings_retained),
                    int(findings_merged),
                    int(findings_rejected),
                    est_cost,
                ),
            )
            if call_records:
                conn.executemany(
                    """
                    INSERT INTO llm_calls (
                        run_id, agent, category, model, language,
                        input_tokens, output_tokens, latency_ms,
                        success, error_type, retry_count, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            run_id,
                            rec["agent"],
                            rec.get("category"),
                            rec["model"],
                            rec["language"],
                            rec.get("input_tokens"),
                            rec.get("output_tokens"),
                            int(rec.get("latency_ms", 0)),
                            1 if rec.get("success", True) else 0,
                            rec.get("error_type"),
                            int(rec.get("retry_count", 0)),
                            rec["created_at"],
                        )
                        for rec in call_records
                    ],
                )


def _row_to_run_metric(row: Any) -> ReviewRunMetricRecord:
    return ReviewRunMetricRecord(
        run_id=row["run_id"],
        started_at=row["started_at"],
        filename=row["filename"],
        language=row["language"],
        mode=row["mode"],
        model=row["model"],
        status=row["status"],
        degraded=bool(row["degraded"]),
        duration_ms=int(row["duration_ms"]),
        llm_calls=int(row["llm_calls"]),
        chunks_total=int(row["chunks_total"]),
        chunks_reviewed=int(row["chunks_reviewed"]),
        findings_candidates=int(row["findings_candidates"]),
        findings_retained=int(row["findings_retained"]),
        findings_merged=int(row["findings_merged"]),
        findings_rejected=int(row["findings_rejected"]),
        est_cost=row["est_cost"],
    )


def list_metric_runs(
    *,
    limit: int = 20,
    offset: int = 0,
    db_path: Path | None = None,
) -> MetricsRunListResponse:
    """Return paginated review_runs metrics ordered newest first."""
    clamped_limit = max(1, min(100, int(limit)))
    safe_offset = max(0, int(offset))

    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            total_row = conn.execute("SELECT COUNT(*) AS cnt FROM review_runs").fetchone()
            total = int(total_row["cnt"]) if total_row else 0
            rows = conn.execute(
                """
                SELECT * FROM review_runs
                ORDER BY started_at DESC
                LIMIT ? OFFSET ?
                """,
                (clamped_limit, safe_offset),
            ).fetchall()

    return MetricsRunListResponse(
        total=total,
        limit=clamped_limit,
        offset=safe_offset,
        items=[_row_to_run_metric(r) for r in rows],
    )


def get_metric_run(
    run_id: str,
    db_path: Path | None = None,
) -> MetricsRunDetailResponse | None:
    """Return a single review_runs row and its llm_calls rows, or None if not found."""
    dashed_id, hex_id = _review_id_variants(run_id)
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            run_row = conn.execute(
                "SELECT * FROM review_runs WHERE run_id IN (?, ?)",
                (dashed_id, hex_id),
            ).fetchone()
            if run_row is None:
                return None
            call_rows = conn.execute(
                """
                SELECT * FROM llm_calls
                WHERE run_id = ?
                ORDER BY id ASC
                """,
                (run_row["run_id"],),
            ).fetchall()

    calls = [
        LLMCallMetricRecord(
            id=int(r["id"]),
            run_id=r["run_id"],
            agent=r["agent"],
            category=r["category"],
            model=r["model"],
            language=r["language"],
            input_tokens=r["input_tokens"],
            output_tokens=r["output_tokens"],
            latency_ms=int(r["latency_ms"]),
            success=bool(r["success"]),
            error_type=r["error_type"],
            retry_count=int(r["retry_count"]),
            created_at=r["created_at"],
        )
        for r in call_rows
    ]
    return MetricsRunDetailResponse(run=_row_to_run_metric(run_row), calls=calls)


def get_stats_summary(db_path: Path | None = None) -> StatsSummaryResponse:
    """Return aggregate review and LLM call telemetry across all stored runs."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            _ensure_schema(conn)
            run_agg = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_runs,
                    COALESCE(AVG(duration_ms), 0.0) AS avg_duration_ms
                FROM review_runs
                """
            ).fetchone()

            call_agg = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_calls,
                    COALESCE(SUM(COALESCE(input_tokens, 0)), 0) AS total_in,
                    COALESCE(SUM(COALESCE(output_tokens, 0)), 0) AS total_out,
                    COALESCE(SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END), 0) AS failed_calls,
                    COALESCE(SUM(CASE WHEN retry_count > 0 THEN 1 ELSE 0 END), 0) AS retried_calls
                FROM llm_calls
                """
            ).fetchone()

            agent_rows = conn.execute(
                """
                SELECT agent, AVG(latency_ms) AS avg_lat
                FROM llm_calls
                GROUP BY agent
                """
            ).fetchall()

            review_rows = conn.execute("SELECT result_json FROM reviews").fetchall()

    findings_by_severity: dict[str, int] = {}
    findings_by_category: dict[str, int] = {}
    for row in review_rows:
        try:
            parsed = json.loads(row["result_json"])
        except Exception:
            continue
        for sev, cnt in (parsed.get("counts_by_severity") or {}).items():
            findings_by_severity[sev] = findings_by_severity.get(sev, 0) + int(cnt)
        for cat, cnt in (parsed.get("counts_by_category") or {}).items():
            findings_by_category[cat] = findings_by_category.get(cat, 0) + int(cnt)

    total_calls = int(call_agg["total_calls"]) if call_agg else 0
    failed_calls = int(call_agg["failed_calls"]) if call_agg else 0
    retried_calls = int(call_agg["retried_calls"]) if call_agg else 0

    return StatsSummaryResponse(
        total_runs=int(run_agg["total_runs"]) if run_agg else 0,
        findings_by_severity=findings_by_severity,
        findings_by_category=findings_by_category,
        avg_duration_ms=round(float(run_agg["avg_duration_ms"] or 0.0), 2),
        total_input_tokens=int(call_agg["total_in"]) if call_agg else 0,
        total_output_tokens=int(call_agg["total_out"]) if call_agg else 0,
        failure_rate=round(failed_calls / total_calls, 4) if total_calls > 0 else 0.0,
        retry_rate=round(retried_calls / total_calls, 4) if total_calls > 0 else 0.0,
        avg_latency_ms_by_agent={
            str(r["agent"]): round(float(r["avg_lat"] or 0.0), 2)
            for r in agent_rows
        },
    )
