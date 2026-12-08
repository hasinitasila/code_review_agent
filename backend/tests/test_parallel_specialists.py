from pathlib import Path
import threading

from pydantic import ValidationError
import pytest

from app.agent.orchestrator import run_review, run_review_with_trace
from app.config import Settings
from app.llm.mock_client import MockLLMClient
from app.schemas import ReviewRequest

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"


def _settings(**overrides) -> Settings:
    defaults = {
        "llm_provider": "mock",
        "max_code_chars": 20000,
        "max_llm_calls_per_review": 10,
        "max_chunks_reviewed": 6,
        "agent_timeout_seconds": 30,
        "review_timeout_seconds": 60,
        "llm_max_retries": 0,
        "specialist_concurrency": 1,
        "specialist_stagger_seconds": 0.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_concurrency_config_validation() -> None:
    assert Settings(specialist_concurrency=1).specialist_concurrency == 1
    assert Settings(specialist_concurrency=4, specialist_stagger_seconds=0.0).specialist_concurrency == 4
    with pytest.raises(ValidationError):
        Settings(specialist_concurrency=0)
    with pytest.raises(ValidationError):
        Settings(specialist_concurrency=5)


def test_parallel_specialists_match_sequential_findings() -> None:
    code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    req = ReviewRequest(code=code, filename="buggy_app.py", language="python", mode="code")
    client = MockLLMClient(delay_seconds=0.0)

    seq_res, seq_trace = run_review_with_trace(req, llm_client=client, settings=_settings(specialist_concurrency=1))
    par_res, _ = run_review_with_trace(req, llm_client=client, settings=_settings(specialist_concurrency=3))

    seq_keys = {(f.category, f.line_start, f.title) for f in seq_res.findings}
    par_keys = {(f.category, f.line_start, f.title) for f in par_res.findings}
    assert par_keys == seq_keys
    assert any(e.type == "agent_start" for e in seq_trace)


def test_budget_is_never_exceeded_under_parallel_concurrency() -> None:
    code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    req = ReviewRequest(code=code, filename="buggy_app.py", language="python", mode="code")
    client = MockLLMClient(delay_seconds=0.01)

    res, _ = run_review_with_trace(
        req,
        llm_client=client,
        settings=_settings(max_llm_calls_per_review=3, specialist_concurrency=3),
    )
    assert res.llm_calls_used <= 3


def test_parallel_fault_isolation_with_mock_fail_agents() -> None:
    code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    req = ReviewRequest(code=code, filename="buggy_app.py", language="python", mode="code")
    client = MockLLMClient(delay_seconds=0.0, fail_agents=["security"])

    res, _ = run_review_with_trace(
        req,
        llm_client=client,
        settings=_settings(specialist_concurrency=3),
    )
    assert res.degraded is True
    assert "security" in res.failed_agents
    assert any(f.category == "bug" for f in res.findings)


def test_parallel_cancellation_stops_workers_promptly() -> None:
    code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    req = ReviewRequest(code=code, filename="buggy_app.py", language="python", mode="code")
    client = MockLLMClient(delay_seconds=0.05)
    cancel_event = threading.Event()

    emitted = []
    for evt in run_review(
        req,
        llm_client=client,
        settings=_settings(specialist_concurrency=3, specialist_stagger_seconds=0.1),
        cancel_event=cancel_event,
    ):
        emitted.append(evt)
        if evt.type == "plan":
            cancel_event.set()

    assert not any(e.type == "done" for e in emitted)
