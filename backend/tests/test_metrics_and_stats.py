import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

from fastapi.testclient import TestClient
import pytest

from app.agent.orchestrator import run_review_with_trace
from app.config import Settings, get_settings
from app.llm.gemini_client import GeminiLLMClient
from app.main import app
from app.review_guard import review_guard
from app.schemas import ReviewRequest
from app.storage import get_review, init_db, list_metric_runs


def test_mock_review_writes_run_and_call_metrics_and_endpoints() -> None:
    review_guard.reset()
    client = TestClient(app)

    resp = client.post(
        "/review",
        json={
            "code": (
                "def greet(user):\n"
                "    return eval(user)\n"
            ),
            "filename": "app.py",
            "language": "python",
            "mode": "code",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    run_id = body["run_id"]
    assert isinstance(run_id, str) and len(run_id) == 32
    uuid.UUID(hex=run_id)

    started_events = [e for e in body["trace"] if e["type"] == "started"]
    assert len(started_events) == 1
    assert started_events[0]["data"]["run_id"] == run_id

    # Saved review id equals run_id
    saved_resp = client.get(f"/reviews/{run_id}")
    assert saved_resp.status_code == 200
    assert saved_resp.json()["id"] == run_id

    # /metrics/runs paginated list
    runs_resp = client.get("/metrics/runs?limit=10&offset=0")
    assert runs_resp.status_code == 200
    runs_data = runs_resp.json()
    assert runs_data["total"] == 1
    assert runs_data["items"][0]["run_id"] == run_id

    # /metrics/runs/{run_id}
    detail_resp = client.get(f"/metrics/runs/{run_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    run_row = detail["run"]
    calls = detail["calls"]

    assert run_row["run_id"] == run_id
    assert run_row["filename"] == "app.py"
    assert run_row["language"] == "python"
    assert run_row["mode"] == "code"
    assert run_row["status"] == "completed"
    assert run_row["degraded"] is False
    assert run_row["llm_calls"] == body["llm_calls_used"]
    assert run_row["llm_calls"] == len(calls)
    assert run_row["chunks_total"] >= run_row["chunks_reviewed"] >= 1
    assert run_row["findings_retained"] == len(body["findings"])
    assert run_row["est_cost"] is None

    assert len(calls) > 0
    for call in calls:
        assert call["run_id"] == run_id
        assert call["agent"] in {"planner", "specialist", "verifier"}
        assert call["input_tokens"] is None
        assert call["output_tokens"] is None
        assert call["success"] is True
        assert call["retry_count"] == 0

    # /stats/summary
    stats_resp = client.get("/stats/summary")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_runs"] == 1
    assert sum(stats["findings_by_severity"].values()) == len(body["findings"])
    assert sum(stats["findings_by_category"].values()) == len(body["findings"])
    assert stats["total_input_tokens"] == 0
    assert stats["total_output_tokens"] == 0
    assert stats["failure_rate"] == 0.0
    assert stats["retry_rate"] == 0.0
    assert set(stats["avg_latency_ms_by_agent"].keys()) >= {"specialist", "verifier"}


def test_failed_llm_call_counted_in_metrics_and_stats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    review_guard.reset()
    monkeypatch.setenv("MOCK_FAIL_AGENTS", "security")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")
    get_settings.cache_clear()

    client = TestClient(app)
    resp = client.post(
        "/review",
        json={
            "code": "def f(x):\n    return eval(x)\n",
            "filename": "sec.py",
            "language": "python",
            "mode": "code",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["degraded"] is True
    run_id = body["run_id"]

    detail = client.get(f"/metrics/runs/{run_id}").json()
    assert detail["run"]["status"] == "degraded"
    assert detail["run"]["degraded"] is True
    failed_calls = [c for c in detail["calls"] if not c["success"]]
    assert len(failed_calls) >= 1
    assert any(
        c["agent"] == "specialist" and c["category"] == "security" and c["error_type"] == "LLMError"
        for c in failed_calls
    )

    stats = client.get("/stats/summary").json()
    assert stats["failure_rate"] > 0.0


def test_metrics_db_error_does_not_break_review(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    review_guard.reset()

    def _broken_save_metrics(**kwargs) -> None:
        raise RuntimeError("simulated sqlite failure")

    monkeypatch.setattr("app.agent.orchestrator.save_run_metrics", _broken_save_metrics)

    client = TestClient(app)
    with caplog.at_level(logging.WARNING):
        resp = client.post(
            "/review",
            json={
                "code": "def add(a, b):\n    return a + b\n",
                "filename": "add.py",
                "language": "python",
                "mode": "code",
            },
        )
    assert resp.status_code == 200
    assert resp.json()["run_id"]
    assert "Failed to persist review run metrics" in caplog.text


def test_delete_review_and_delete_all_cascade_to_metrics() -> None:
    review_guard.reset()
    client = TestClient(app)

    r1 = client.post(
        "/review",
        json={"code": "x = 1\n", "filename": "a.py", "language": "python", "mode": "code"},
    )
    r2 = client.post(
        "/review",
        json={"code": "y = 2\n", "filename": "b.py", "language": "python", "mode": "code"},
    )
    assert r1.status_code == 200 and r2.status_code == 200
    id1 = r1.json()["run_id"]
    id2 = r2.json()["run_id"]

    del_one = client.delete(f"/reviews/{id1}")
    assert del_one.status_code == 200
    assert client.get(f"/metrics/runs/{id1}").status_code == 404
    assert client.get(f"/metrics/runs/{id2}").status_code == 200

    del_all = client.delete("/reviews?confirm=true")
    assert del_all.status_code == 200
    assert client.get("/metrics/runs").json()["total"] == 0
    assert client.get("/stats/summary").json()["total_runs"] == 0


def test_old_v1_database_migrates_cleanly_to_v2(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_v1.db"
    legacy_id = str(uuid.uuid4())
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_version (version) VALUES (1)")
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT INTO settings (key, value) VALUES ('store_code', 'true')")
    conn.execute(
        """
        CREATE TABLE reviews (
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
        """
        INSERT INTO reviews (
            id, created_at, filename, language, mode, code_hash,
            code, stored_code, result_json, trace_json,
            degraded, duration_ms, model, provider, finding_count
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            legacy_id,
            "2026-01-01T00:00:00+00:00",
            "old.py",
            "python",
            "code",
            "abc",
            "x = 1",
            1,
            '{"findings":[],"summary":"ok","counts_by_severity":{},"counts_by_category":{},"llm_calls_used":0,"tools_called":[],"duration_ms":10,"warnings":[],"degraded":false,"failed_agents":[]}',
            "[]",
            0,
            10,
            "mock-reviewer-v1",
            "mock",
            0,
        ),
    )
    conn.commit()
    conn.close()

    init_db(db_file)
    migrated_review = get_review(legacy_id, db_path=db_file)
    assert migrated_review is not None
    assert migrated_review.filename == "old.py"
    assert list_metric_runs(db_path=db_file).total == 0

    check_conn = sqlite3.connect(str(db_file))
    version = check_conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()[0]
    tables = {
        row[0]
        for row in check_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    check_conn.close()
    assert version == 2
    assert {"review_runs", "llm_calls"}.issubset(tables)


def test_est_cost_computed_when_pricing_env_vars_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_genai = MagicMock()
    responses = [
        SimpleNamespace(
            text='{"action":"final","thinking":"Done","findings":[]}',
            usage_metadata=SimpleNamespace(prompt_token_count=1000, candidates_token_count=500),
        ),
        SimpleNamespace(
            text='{"action":"final","thinking":"Done","findings":[]}',
            usage_metadata=SimpleNamespace(prompt_token_count=1000, candidates_token_count=500),
        ),
    ]
    fake_genai.models.generate_content.side_effect = responses
    monkeypatch.setattr(
        "app.llm.gemini_client.genai.Client",
        lambda **kwargs: fake_genai,
    )

    cfg = Settings(
        llm_provider="gemini",
        gemini_api_key="AIza" + "FakePricingKey0123456789abcdefghijklm",
        llm_max_retries=0,
        llm_price_input_per_mtok=1.0,
        llm_price_output_per_mtok=2.0,
    )
    client = GeminiLLMClient(
        api_key=cfg.gemini_api_key,
        model=cfg.gemini_model,
        max_retries=0,
    )

    result, _ = run_review_with_trace(
        ReviewRequest(code="x = 1\n", filename="cost.py", language="python"),
        llm_client=client,
        settings=cfg,
    )
    assert result.run_id is not None

    api_client = TestClient(app)
    detail = api_client.get(f"/metrics/runs/{result.run_id}").json()
    # 2 calls * (1000 in * $1/1M + 500 out * $2/1M) = 2 * ($0.001 + $0.001) = $0.004
    assert detail["run"]["est_cost"] == pytest.approx(0.004)
    assert all(c["input_tokens"] == 1000 and c["output_tokens"] == 500 for c in detail["calls"])
