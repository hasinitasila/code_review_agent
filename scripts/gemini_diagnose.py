"""Diagnostic script for verifying real Gemini API connectivity, schemas, and full review."""

from collections import Counter
from pathlib import Path
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.orchestrator import run_review_with_trace  # noqa: E402
from app.agent.prompts import ReviewPlan, SpecialistTurn, VerifierOutput  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.llm.gemini_client import GeminiLLMClient  # noqa: E402
from app.schemas import ReviewRequest  # noqa: E402


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "[REDACTED]") if secret else text


def _usage_summary(usage: Any) -> str:
    if usage is None:
        return "n/a"
    prompt_tokens = getattr(usage, "prompt_token_count", None)
    candidates_tokens = getattr(usage, "candidates_token_count", None)
    thoughts_tokens = getattr(usage, "thoughts_token_count", None)
    total_tokens = getattr(usage, "total_token_count", None)
    return (
        f"prompt={prompt_tokens}, output={candidates_tokens}, "
        f"thoughts={thoughts_tokens}, total={total_tokens}"
    )


def main() -> int:
    settings = load_settings()
    if not settings.key_configured:
        print(
            "STOP: GEMINI_API_KEY is missing. Add GEMINI_API_KEY to backend/.env "
            "or the environment and re-run scripts/gemini_diagnose.py."
        )
        return 1

    print(
        f"Config: model={settings.gemini_model}, "
        f"llm_timeout={settings.llm_timeout_seconds}s, "
        f"agent_timeout={settings.agent_timeout_seconds}s"
    )

    client = GeminiLLMClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        retry_base_seconds=settings.llm_retry_base_seconds,
        fallback_model=settings.gemini_fallback_model,
    )

    all_ok = True

    # a. Tiny generate_text auth check
    print("\n[a] Auth check (generate_text)...")
    t0 = time.monotonic()
    try:
        reply = client.generate_text(
            system="Reply with OK only.",
            prompt="Ping",
        )
        dt = time.monotonic() - t0
        print(f"PASS ({dt:.2f}s): {reply[:80]!r}")
    except Exception as exc:
        dt = time.monotonic() - t0
        all_ok = False
        print(f"FAIL ({dt:.2f}s): {_redact(str(exc), settings.gemini_api_key)}")

    # b. List models and check GEMINI_MODEL availability for generateContent
    print("\n[b] Listing models via SDK...")
    try:
        generate_content_models: list[str] = []
        for model in client._client.models.list():
            name = str(getattr(model, "name", "") or "")
            short_name = name.removeprefix("models/")
            actions = list(getattr(model, "supported_actions", None) or [])
            if not actions or "generateContent" in actions:
                generate_content_models.append(short_name)

        available = settings.gemini_model in generate_content_models
        print(
            f"Model {settings.gemini_model!r} available for generateContent: {available}"
        )
        if not available:
            all_ok = False
            flash_models = [
                m for m in generate_content_models if "flash" in m.lower()
            ][:5]
            print("Available flash-tier model IDs (up to 5):")
            for m in flash_models:
                print(f"  - {m}")
    except Exception as exc:
        all_ok = False
        print(f"FAIL listing models: {_redact(str(exc), settings.gemini_api_key)}")

    # c. Structured JSON check for ReviewPlan, SpecialistTurn, VerifierOutput
    print("\n[c] Structured JSON checks (generate_json + usage_metadata)...")
    schema_cases = [
        (
            "ReviewPlan",
            ReviewPlan,
            "You are a code review planner. Return valid JSON.",
            "Plan a review for a 10-line Python snippet with 1 chunk (index 0).",
        ),
        (
            "SpecialistTurn",
            SpecialistTurn,
            "You are a security specialist. Return valid JSON with action='final'.",
            "Review `eval(x)` on line 1 and return final findings.",
        ),
        (
            "VerifierOutput",
            VerifierOutput,
            "You are a review verifier. Return valid JSON.",
            "Verify 0 candidate findings and provide a one-sentence summary.",
        ),
    ]

    for label, schema, sys_prompt, user_prompt in schema_cases:
        last_usage: list[Any] = []
        orig_generate = client._client.models.generate_content

        def _wrapped_generate(*args: Any, **kwargs: Any) -> Any:
            resp = orig_generate(*args, **kwargs)
            last_usage.append(getattr(resp, "usage_metadata", None))
            return resp

        client._client.models.generate_content = _wrapped_generate  # type: ignore[method-assign]
        t0 = time.monotonic()
        try:
            parsed = client.generate_json(sys_prompt, user_prompt, schema)
            dt = time.monotonic() - t0
            usage_str = _usage_summary(last_usage[-1] if last_usage else None)
            print(
                f"  {label}: PASS ({dt:.2f}s) | tokens: {usage_str} | "
                f"type={type(parsed).__name__}"
            )
        except Exception as exc:
            dt = time.monotonic() - t0
            all_ok = False
            usage_str = _usage_summary(last_usage[-1] if last_usage else None)
            print(
                f"  {label}: FAIL ({dt:.2f}s) | tokens: {usage_str} | "
                f"error={_redact(str(exc), settings.gemini_api_key)}"
            )
        finally:
            client._client.models.generate_content = orig_generate  # type: ignore[method-assign]

    # d. Full review of backend/samples/buggy_app.py
    print("\n[d] Full review of backend/samples/buggy_app.py...")
    sample_path = BACKEND_DIR / "samples" / "buggy_app.py"
    code = sample_path.read_text(encoding="utf-8")
    live_settings = settings.model_copy(update={"llm_provider": "gemini"})
    req = ReviewRequest(
        code=code,
        filename="buggy_app.py",
        language="python",
        mode="code",
    )
    t0 = time.monotonic()
    try:
        result, trace = run_review_with_trace(
            req,
            llm_client=client,
            settings=live_settings,
        )
        dt = time.monotonic() - t0
        events_by_type = dict(Counter(evt.type for evt in trace))
        print(f"  events_by_type: {events_by_type}")
        print(f"  llm_calls_used: {result.llm_calls_used}")
        print(f"  warnings ({len(result.warnings)}): {result.warnings}")
        print(f"  degraded: {result.degraded} | failed_agents: {result.failed_agents}")
        print(f"  findings: {len(result.findings)} | duration: {result.duration_ms}ms (wall {dt:.2f}s)")
        if result.degraded:
            all_ok = False
    except Exception as exc:
        dt = time.monotonic() - t0
        all_ok = False
        print(f"FAIL ({dt:.2f}s): {_redact(str(exc), settings.gemini_api_key)}")

    return 0 if all_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
