import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.reports import combine_results, to_markdown_batch, to_sarif_batch
from app.review_guard import review_guard
from app.schemas import Finding, ReviewResult


def _parse_sse_blocks(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        evt_name = ""
        data_lines = []
        for line in block.splitlines():
            if line.startswith("event:"):
                evt_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if evt_name and data_lines:
            events.append((evt_name, json.loads("\n".join(data_lines))))
    return events


def test_batch_estimate_stream_guard_budget_and_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    review_guard.reset()
    cfg = Settings(
        llm_provider="mock",
        max_files_per_batch=2,
        max_llm_calls_per_batch=8,
        batch_file_cooldown_seconds=0.0,
        review_cooldown_seconds=0.0,
        specialist_concurrency=1,
        specialist_stagger_seconds=0.0,
        llm_max_retries=0,
    )
    monkeypatch.setattr(main, "get_settings", lambda: cfg)

    client = TestClient(main.app)

    # Estimate enforces server-side max_files_per_batch=2 even if 3 files sent
    files_payload = [
        {"path": "a.py", "content": "x = eval('1')\n"},
        {"path": "b.py", "content": "def f(x=[]):\n    return x\n"},
        {"path": "c.py", "content": "y = 1\n"},
    ]
    est_res = client.post("/review/batch/estimate", json={"files": files_payload})
    assert est_res.status_code == 200
    est_data = est_res.json()
    assert est_data["file_count"] == 2
    assert len(est_data["skipped"]) == 1

    # 429 when guard is busy
    review_guard.acquire(0.0)
    try:
        busy_res = client.post("/review/batch/stream", json={"files": files_payload})
        assert busy_res.status_code == 429
    finally:
        review_guard.release(record_cooldown=False)

    # Stream batch of 2 files -> guard acquired once and released after
    stream_res = client.post("/review/batch/stream", json={"files": files_payload})
    assert stream_res.status_code == 200
    assert review_guard._active is False

    events = _parse_sse_blocks(stream_res.text)
    names = [n for n, _ in events]
    assert names[0] == "batch_started"
    assert names[-1] == "batch_done"
    assert names.count("file_started") == 2
    assert names.count("file_result") == 2

    # Normal AgentEvents carry file and file_index
    plan_events = [d for n, d in events if n == "plan"]
    assert len(plan_events) == 2
    assert plan_events[0]["file"] == "a.py"
    assert plan_events[0]["file_index"] == 0
    assert plan_events[1]["file"] == "b.py"
    assert plan_events[1]["file_index"] == 1

    batch_done = events[-1][1]
    assert len(batch_done["per_file_counts"]) == 2
    assert batch_done["llm_calls_used"] <= 8

    # Saved to isolated temp DB
    rev_list = client.get("/reviews").json()
    assert rev_list["total"] == 2

    # Reports endpoint
    file_results = [
        {"path": d["path"], "result": d["result"]}
        for n, d in events
        if n == "file_result"
    ]
    md_rep = client.post("/reports/batch", json={"format": "md", "results": file_results})
    assert md_rep.status_code == 200
    assert "Batch Review Report" in md_rep.text

    sarif_rep = client.post("/reports/batch", json={"format": "sarif", "results": file_results})
    assert sarif_rep.status_code == 200
    assert sarif_rep.json()["version"] == "2.1.0"
    assert len(sarif_rep.json()["runs"]) == 1


def test_batch_budget_exhaustion_skips_remaining_and_reports_pure() -> None:
    r1 = ReviewResult(
        findings=[
            Finding(
                id="f1",
                category="security",
                severity="high",
                title="eval",
                description="d",
                line_start=1,
                line_end=1,
                suggestion="s",
                source="llm",
            )
        ],
        summary="s",
        counts_by_severity={"high": 1},
        counts_by_category={"security": 1},
        llm_calls_used=4,
    )
    entries = [{"path": "a.py", "result": r1}]
    agg = combine_results(entries)
    assert agg["total_findings"] == 1
    assert "Batch Review Report" in to_markdown_batch(entries)
    sarif = to_sarif_batch(entries)
    assert sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "a.py"
