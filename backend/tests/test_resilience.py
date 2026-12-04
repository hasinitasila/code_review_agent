import json
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import TypeVar
from unittest.mock import MagicMock

from google.genai import errors
from pydantic import BaseModel
import pytest

from app.agent.events import truncate_thinking
from app.agent.orchestrator import run_review_with_trace
from app.agent.prompts import SpecialistTurn
from app.agent.verifier import merge_duplicate_findings, merge_finding_sources
from app.config import Settings
from app.llm.base import LLMCancelledError, LLMClient, LLMConfigurationError, LLMError
from app.llm.gemini_client import GeminiLLMClient
from app.llm.mock_client import MockLLMClient
from app.llm.retry import retry_context
from app.schemas import Finding, ReviewRequest

T = TypeVar("T", bound=BaseModel)

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"


class _Flaky503LLM(LLMClient):
    provider_name = "gemini"
    model_name = "flaky-stub"

    def __init__(self, fail_times: int = 2) -> None:
        self._delegate = MockLLMClient(delay_seconds=0.0)
        self._fail_times = fail_times
        self.planner_attempts = 0

    def generate_text(self, system: str, prompt: str) -> str:
        return self._delegate.generate_text(system, prompt)

    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        if "Lead Orchestrator" in system:
            self.planner_attempts += 1
            if self.planner_attempts <= self._fail_times:
                raise LLMError("Gemini is temporarily busy (503)", status_code=503)
        return self._delegate.generate_json(system, prompt, schema)


def test_503_retries_twice_then_succeeds_without_sleeping() -> None:
    recorded_sleeps: list[float] = []

    flaky = _Flaky503LLM(fail_times=2)
    cfg = Settings(
        llm_provider="mock",
        llm_max_retries=2,
        llm_retry_base_seconds=2.0,
        max_llm_calls_per_review=6,
    )
    buggy_code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")

    with retry_context(sleep_fn=recorded_sleeps.append):
        result, trace = run_review_with_trace(
            ReviewRequest(code=buggy_code, filename="buggy_app.py", language="python"),
            llm_client=flaky,
            settings=cfg,
        )

    assert flaky.planner_attempts == 3
    assert len(recorded_sleeps) == 2
    assert 2.0 <= recorded_sleeps[0] < 2.5
    assert 4.0 <= recorded_sleeps[1] < 4.5
    assert result.degraded is False
    assert result.failed_agents == []
    # Retries must not count against MAX_LLM_CALLS_PER_REVIEW
    assert result.llm_calls_used == 6
    retry_warnings = [
        e for e in trace if e.type == "warning" and "retrying in" in e.message.lower()
    ]
    assert len(retry_warnings) == 2


class _AlwaysFailingLLM(LLMClient):
    provider_name = "gemini"
    model_name = "always-down-stub"

    def generate_text(self, system: str, prompt: str) -> str:
        raise LLMError("Gemini is temporarily busy (503)", status_code=503)

    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        raise LLMError("Gemini is temporarily busy (503)", status_code=503)


def test_always_failing_client_marks_degraded_and_returns_static_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("app.llm.retry.time.sleep", sleeps.append)

    cfg = Settings(llm_provider="mock", llm_max_retries=2, llm_retry_base_seconds=2.0)
    buggy_code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")

    result, _ = run_review_with_trace(
        ReviewRequest(code=buggy_code, filename="buggy_app.py", language="python"),
        llm_client=_AlwaysFailingLLM(),
        settings=cfg,
    )

    assert result.degraded is True
    assert result.failed_agents == [
        "planner",
        "bug",
        "security",
        "performance",
        "style",
        "verifier",
    ]
    assert "partial review" in result.summary.lower()
    assert len(result.findings) >= 5
    assert all(f.source in ("ruff", "bandit", "ruff+bandit") for f in result.findings)


class _PartialFailingLLM(LLMClient):
    provider_name = "gemini"
    model_name = "partial-stub"

    def __init__(self) -> None:
        self._delegate = MockLLMClient(delay_seconds=0.0)

    def generate_text(self, system: str, prompt: str) -> str:
        return self._delegate.generate_text(system, prompt)

    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        if any(
            marker in system
            for marker in (
                "'security' Specialist",
                "'performance' Specialist",
                "'style' Specialist",
            )
        ):
            raise LLMError("Gemini is temporarily busy (503)", status_code=503)
        return self._delegate.generate_json(system, prompt, schema)


def test_partial_specialist_failure_lists_failed_agents(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.llm.retry.time.sleep", lambda _s: None)
    cfg = Settings(llm_provider="mock", llm_max_retries=1, llm_retry_base_seconds=1.0)
    buggy_code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")

    result, _ = run_review_with_trace(
        ReviewRequest(code=buggy_code, filename="buggy_app.py", language="python"),
        llm_client=_PartialFailingLLM(),
        settings=cfg,
    )

    assert result.degraded is True
    assert result.failed_agents == ["security", "performance", "style"]
    assert "security, performance and style agents did not complete" in result.summary


def test_gemini_client_invalid_key_not_retried_and_429_hint_capped_and_fallback() -> None:
    sleeps: list[float] = []
    warnings: list[str] = []

    client = GeminiLLMClient(
        api_key="fake-key",
        model="primary-model",
        max_retries=2,
        retry_base_seconds=2.0,
        fallback_model="fallback-model",
        sleep_fn=sleeps.append,
    )
    client._client = MagicMock()

    # 1. Invalid key (401) must NOT retry or use fallback
    client._client.models.generate_content.side_effect = errors.APIError(
        401,
        {"error": {"code": 401, "status": "UNAUTHENTICATED", "message": "API_KEY_INVALID"}},
    )
    with retry_context(on_warning=warnings.append):
        with pytest.raises(LLMConfigurationError):
            client.generate_text("sys", "hi")
    assert client._client.models.generate_content.call_count == 1
    assert sleeps == []
    assert warnings == []

    # 2. 429 with retryDelay=25s respects hint capped at 15s, then tries fallback on exhaustion
    sleeps.clear()
    warnings.clear()
    client._client.models.generate_content.reset_mock()
    err_429 = errors.APIError(
        429,
        {
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "message": "Quota exceeded. Please retry in 25s.",
            }
        },
    )
    client._client.models.generate_content.side_effect = [
        err_429,
        err_429,
        err_429,
        SimpleNamespace(text="Fallback reply OK"),
    ]
    with retry_context(on_warning=warnings.append):
        reply = client.generate_text("sys", "hi")
    assert reply == "Fallback reply OK"
    assert sleeps == [15.0, 15.0]
    assert len(warnings) == 3
    assert "trying fallback model fallback-model" in warnings[-1]


def test_cancellation_stops_retries_immediately() -> None:
    sleeps: list[float] = []
    cancel_event = threading.Event()

    def _cancel_on_first_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        cancel_event.set()

    client = GeminiLLMClient(
        api_key="fake-key",
        model="primary-model",
        max_retries=2,
        retry_base_seconds=2.0,
        fallback_model="fallback-model",
        sleep_fn=_cancel_on_first_sleep,
    )
    client._client = MagicMock()
    client._client.models.generate_content.side_effect = errors.APIError(
        503,
        {"error": {"code": 503, "status": "UNAVAILABLE", "message": "high demand"}},
    )

    with retry_context(cancel_event=cancel_event):
        with pytest.raises(LLMCancelledError):
            client.generate_json(
                "sys",
                "prompt",
                SpecialistTurn,
            )

    # Stopped after the 1st failure/wait, did not run remaining retries or fallback
    assert client._client.models.generate_content.call_count == 1
    assert len(sleeps) == 1


def test_truncate_thinking_word_boundary_and_source_merging() -> None:
    text = "Analyzing potential SQL injection vulnerabilities across user inputs in detail"
    shortened = truncate_thinking(text, max_len=38)
    assert shortened.endswith("...")
    assert not shortened.startswith("Analyzing potential SQL injection vul")
    assert shortened == "Analyzing potential SQL injection..."

    assert merge_finding_sources("ruff", "llm") == "ruff+llm"
    assert merge_finding_sources("llm", "bandit") == "bandit+llm"
    assert merge_finding_sources("ruff+bandit", "llm") == "ruff+bandit+llm"

    f1 = Finding(
        id="1",
        category="security",
        severity="medium",
        title="S608: SQL injection",
        description="Static check",
        line_start=16,
        line_end=16,
        suggestion="Use params.",
        source="ruff",
    )
    f2 = Finding(
        id="2",
        category="security",
        severity="high",
        title="SQL query built via f-string",
        description="LLM detected dynamic SQL interpolation.",
        line_start=16,
        line_end=16,
        suggestion="Use parameterized query.",
        source="llm",
    )
    merged, count = merge_duplicate_findings([f1, f2])
    assert count == 1
    assert len(merged) == 1
    assert merged[0].source == "ruff+llm"


def test_mock_fail_agents_triggers_degraded_review() -> None:
    cfg = Settings(
        llm_provider="mock",
        mock_fail_agents="security,style",
        llm_max_retries=0,
    )
    buggy_code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")

    result, _ = run_review_with_trace(
        ReviewRequest(code=buggy_code, filename="buggy_app.py", language="python"),
        settings=cfg,
    )

    assert result.degraded is True
    assert result.failed_agents == ["security", "style"]
    assert "security and style agents did not complete" in result.summary
    assert len(result.findings) >= 5
