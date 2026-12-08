import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.review_guard import review_guard
from app.schemas import Finding, ReviewRequest, ReviewResult
from app.storage import (
    delete_all_reviews,
    delete_review,
    get_history_settings,
    get_review,
    list_reviews,
    save_review,
    update_history_settings,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_reviews.db"
    monkeypatch.setenv("REVIEW_DB_PATH", str(db_file))
    review_guard._last_finished_at = 0.0
    return db_file


def test_storage_import_in_fresh_interpreter() -> None:
    proc = subprocess.run(
        [sys.executable, "-c", "import app.storage; print('ok')"],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "ok" in proc.stdout


def test_storage_crud_pagination_filters_and_privacy(temp_db: Path) -> None:
    req1 = ReviewRequest(
        code="x = eval(input())\n",
        filename="alpha.py",
        language="python",
        mode="code",
    )
    res1 = ReviewResult(
        findings=[
            Finding(
                id="f1",
                category="security",
                severity="high",
                title="Unsafe eval()",
                description="Eval executes arbitrary code",
                line_start=1,
                line_end=1,
                suggestion="Use literal_eval",
                fixed_code="ast.literal_eval(input())",
                source="llm",
            )
        ],
        summary="1 issue",
        counts_by_severity={"high": 1},
        counts_by_category={"security": 1},
        duration_ms=42,
        degraded=False,
    )
    saved1 = save_review(
        request=req1,
        result=res1,
        trace=[{"id": "1", "type": "started", "agent": "orchestrator", "message": "go", "timestamp": "2026-01-01T00:00:00Z"}],
        model="mock-reviewer-v1",
        provider="mock",
    )
    assert saved1.stored_code is True
    assert saved1.finding_count == 1

    # Enable privacy mode (store_code = False)
    settings = update_history_settings(False)
    assert settings.store_code is False
    assert get_history_settings().store_code is False

    req2 = ReviewRequest(
        code="const x = eval(y);\n",
        filename="beta.js",
        language="javascript",
        mode="code",
    )
    res2 = ReviewResult(
        findings=[
            Finding(
                id="f2",
                category="security",
                severity="high",
                title="Unsafe eval()",
                description="Eval in JS",
                line_start=1,
                line_end=1,
                suggestion="Avoid eval",
                fixed_code="JSON.parse(y)",
                source="llm",
            )
        ],
        summary="Degraded run",
        counts_by_severity={"high": 1},
        counts_by_category={"security": 1},
        duration_ms=25,
        degraded=True,
    )
    saved2 = save_review(
        request=req2,
        result=res2,
        trace=[
            {
                "id": "2",
                "type": "finding",
                "agent": "security_specialist",
                "message": "Found",
                "timestamp": "2026-01-01T00:00:01Z",
                "data": {"fixed_code": "JSON.parse(y)"},
            }
        ],
        model="mock-reviewer-v1",
        provider="mock",
    )
    assert saved2.stored_code is False

    detail2 = get_review(saved2.id)
    assert detail2 is not None
    assert detail2.code is None
    assert detail2.stored_code is False
    assert detail2.result.findings[0].fixed_code is None
    assert detail2.trace[0].data["fixed_code"] is None

    # Filters & pagination
    all_list = list_reviews(limit=200, offset=0)
    assert all_list.limit == 100
    assert all_list.total == 2
    assert all_list.items[0].id == saved2.id

    degraded_only = list_reviews(degraded=True)
    assert degraded_only.total == 1
    assert degraded_only.items[0].id == saved2.id

    js_only = list_reviews(language="javascript", q="beta")
    assert js_only.total == 1

    assert delete_review(saved1.id) is True
    assert get_review(saved1.id) is None

    deleted = delete_all_reviews()
    assert deleted.deleted == 1


def test_history_endpoints_validation_and_settings(temp_db: Path) -> None:
    client = TestClient(app)

    # Settings endpoints
    res_get = client.get("/settings/history")
    assert res_get.status_code == 200
    assert res_get.json() == {"store_code": True}

    res_put = client.put("/settings/history", json={"store_code": False})
    assert res_put.status_code == 200
    assert res_put.json() == {"store_code": False}

    # Bad UUID & unknown UUID
    assert client.get("/reviews/not-a-uuid").status_code == 400
    assert client.delete("/reviews/not-a-uuid").status_code == 400

    unknown = str(uuid.uuid4())
    assert client.get(f"/reviews/{unknown}").status_code == 404
    assert client.delete(f"/reviews/{unknown}").status_code == 404

    # Delete all requires confirm=true
    assert client.delete("/reviews").status_code == 400
    assert client.delete("/reviews?confirm=true").status_code == 200


def test_storage_failure_does_not_break_review_or_stream(
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(**kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr("app.main.save_review", boom)
    monkeypatch.setenv("REVIEW_COOLDOWN_SECONDS", "0")
    client = TestClient(app)

    res = client.post(
        "/review",
        json={"code": "x = eval('1')\n", "filename": "a.py", "language": "python", "mode": "code"},
    )
    assert res.status_code == 200
    assert len(res.json()["findings"]) >= 1

    review_guard._last_finished_at = 0.0
    stream_res = client.post(
        "/review/stream",
        json={"code": "x = eval('1')\n", "filename": "a.py", "language": "python", "mode": "code"},
    )
    assert stream_res.status_code == 200
    assert "Could not save review history" in stream_res.text
    assert "event: result" in stream_res.text


def _snapshot_file(path: Path) -> tuple[bool, int | None, int | None]:
    if not path.exists():
        return (False, None, None)
    stat = path.stat()
    return (True, stat.st_mtime_ns, stat.st_size)


def test_post_review_uses_isolated_temp_db_and_not_default_db(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    default_db = BACKEND_DIR / "data" / "reviews.db"
    # Compare existence, mtime, and size before/after because earlier manual runs
    # or pre-existing files may already be present at the default path.
    before = _snapshot_file(default_db)

    monkeypatch.setenv("REVIEW_COOLDOWN_SECONDS", "0")
    review_guard._last_finished_at = 0.0
    client = TestClient(app)

    res = client.post(
        "/review",
        json={
            "code": "x = eval('1')\n",
            "filename": "isolated.py",
            "language": "python",
            "mode": "code",
        },
    )
    assert res.status_code == 200

    list_res = client.get("/reviews")
    assert list_res.status_code == 200
    assert list_res.json()["total"] >= 1

    after = _snapshot_file(default_db)
    assert after == before
