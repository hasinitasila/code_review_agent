import os

import pytest

from app.agent.orchestrator import run_review_with_trace
from app.agent.prompts import ReviewPlan
from app.config import load_settings
from app.llm.gemini_client import GeminiLLMClient
from app.schemas import ReviewRequest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("RUN_LIVE_TESTS") != "1",
        reason="Live Gemini tests require RUN_LIVE_TESTS=1",
    ),
]


def _get_live_client_and_settings():
    cfg = load_settings()
    if not cfg.key_configured:
        pytest.fail(
            "GEMINI_API_KEY is missing. Add GEMINI_API_KEY to backend/.env or environment."
        )
    live_cfg = cfg.model_copy(
        update={
            "llm_provider": "gemini",
            "max_llm_calls_per_review": 6,
        }
    )
    client = GeminiLLMClient(
        api_key=live_cfg.gemini_api_key,
        model=live_cfg.gemini_model,
        timeout_seconds=live_cfg.llm_timeout_seconds,
        max_retries=live_cfg.llm_max_retries,
        retry_base_seconds=live_cfg.llm_retry_base_seconds,
        fallback_model=live_cfg.gemini_fallback_model,
    )
    return client, live_cfg


def test_live_auth_generate_text() -> None:
    client, _ = _get_live_client_and_settings()
    reply = client.generate_text(
        system="Reply with the single word OK.",
        prompt="Ping",
    )
    assert isinstance(reply, str) and len(reply.strip()) > 0


def test_live_structured_json_review_plan() -> None:
    client, _ = _get_live_client_and_settings()
    plan = client.generate_json(
        system="You are a code review planner. Return valid JSON matching the schema.",
        prompt="Plan a review for a 10-line Python module with chunk index 0.",
        schema=ReviewPlan,
    )
    assert isinstance(plan, ReviewPlan)
    assert len(plan.specialists) >= 1


def test_live_tiny_sql_injection_review_finds_security_issue() -> None:
    client, live_cfg = _get_live_client_and_settings()
    code = (
        "import sqlite3\n"
        "\n"
        "def get_user(conn, username):\n"
        '    query = f"SELECT id, name FROM users WHERE username = \'{username}\'"\n'
        "    cur = conn.cursor()\n"
        "    cur.execute(query)\n"
        "    return cur.fetchone()\n"
    )
    result, _ = run_review_with_trace(
        ReviewRequest(
            code=code,
            filename="user_lookup.py",
            language="python",
            mode="code",
        ),
        llm_client=client,
        settings=live_cfg,
    )
    assert result.llm_calls_used <= 6
    assert any(f.category == "security" for f in result.findings)
