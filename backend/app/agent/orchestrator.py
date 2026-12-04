import threading
import time
from typing import Any, Callable, Iterator, Optional

from app.agent.events import AgentEvent, make_event, truncate_thinking
from app.agent.prompts import PlanReason, ReviewPlan, build_planner_prompts
from app.agent.specialists import run_specialist
from app.agent.state import ReviewRunState
from app.agent.verifier import (
    compute_counts,
    run_verifier,
    validate_and_finalize_findings,
)
from app.config import Settings, get_settings
from app.llm.base import LLMCancelledError, LLMClient, LLMError
from app.llm.factory import get_llm_client
from app.schemas import Category, Finding, ReviewRequest, ReviewResult
from app.tools.diff_parser import rebuild_changed_code_with_context
from app.tools.registry import call_tool

ALL_CATEGORIES: list[Category] = ["bug", "security", "performance", "style"]


def _emit_tool(
    agent: str,
    tool_name: str,
    args: dict[str, Any],
    state: ReviewRunState,
) -> tuple[AgentEvent, AgentEvent, dict[str, Any]]:
    state.record_tool(tool_name)
    call_evt = make_event(
        "tool_call",
        agent,
        f"Running tool {tool_name}.",
        data={"tool": tool_name},
    )
    t0 = time.monotonic()
    result = call_tool(tool_name, args)
    duration_ms = int((time.monotonic() - t0) * 1000)
    ok = bool(result.get("ok"))
    res_evt = make_event(
        "tool_result",
        agent,
        f"Tool {tool_name} {'completed' if ok else 'failed'}.",
        data={"tool": tool_name, "ok": ok},
        duration_ms=duration_ms,
    )
    return call_evt, res_evt, result


def _fallback_plan(chunks: list[dict[str, Any]], reason: str) -> ReviewPlan:
    return ReviewPlan(
        specialists=list(ALL_CATEGORIES),
        chunk_indices=list(range(len(chunks))),
        reasons=[PlanReason(target=cat, reason=reason) for cat in ALL_CATEGORIES],
        reasoning=reason,
    )


def _format_english_list(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _build_degraded_summary(
    failed_agents: list[str],
    base_summary: str,
    llm_unavailable: bool,
) -> str:
    specialist_set = set(ALL_CATEGORIES)
    if all(agent in specialist_set for agent in failed_agents):
        noun = "agent" if len(failed_agents) == 1 else "agents"
        who = f"{_format_english_list(failed_agents)} {noun}"
    else:
        who = _format_english_list(failed_agents)

    notice = (
        f"Partial review: {who} did not complete. "
        "Static analysis findings are still included."
    )
    if llm_unavailable:
        return f"{notice} (LLM review was unavailable.)"
    if base_summary:
        return f"{notice} {base_summary}"
    return notice


def run_review(
    request: ReviewRequest,
    llm_client: LLMClient | None = None,
    settings: Settings | None = None,
    cancel_event: threading.Event | None = None,
    live_event_sink: Optional[Callable[[AgentEvent], None]] = None,
) -> Iterator[AgentEvent]:
    """Execute the full agentic code review pipeline and yield AgentEvent steps."""
    cfg = settings or get_settings()
    client = llm_client or get_llm_client(cfg)
    state = ReviewRunState(
        start_time=time.monotonic(),
        max_llm_calls=cfg.max_llm_calls_per_review,
        agent_timeout_seconds=cfg.agent_timeout_seconds,
        review_timeout_seconds=cfg.review_timeout_seconds,
        llm_max_retries=cfg.llm_max_retries,
        llm_retry_base_seconds=cfg.llm_retry_base_seconds,
        cancel_event=cancel_event,
        live_event_sink=live_event_sink,
    )

    yield make_event(
        "started",
        "orchestrator",
        f"Starting {request.mode} review using {client.provider_name} ({client.model_name}).",
        data={
            "mode": request.mode,
            "filename": request.filename,
            "provider": client.provider_name,
            "model": client.model_name,
        },
    )

    # Stage a) Prepare input and enforce MAX_CODE_CHARS
    if len(request.code) > cfg.max_code_chars:
        msg = (
            f"Input exceeds MAX_CODE_CHARS limit ({len(request.code)} > {cfg.max_code_chars} characters). "
            "Please submit a smaller snippet or diff."
        )
        yield make_event("error", "orchestrator", msg)
        return

    target_filename = request.filename or "snippet.py"
    target_language = request.language or "python"
    target_code = request.code

    if request.mode == "diff":
        call_evt, res_evt, diff_res = _emit_tool(
            "orchestrator",
            "parse_diff",
            {"diff_text": request.code},
            state,
        )
        yield call_evt
        yield res_evt
        parsed_diff = diff_res.get("result") or {}
        rebuilt = rebuild_changed_code_with_context(parsed_diff)
        if rebuilt:
            non_empty = [f for f in rebuilt if f.get("code", "").strip()]
            if non_empty:
                target_filename = non_empty[0].get("filename") or target_filename
                target_code = "\n".join(f["code"] for f in non_empty)
            else:
                target_code = ""
        else:
            warn_msg = "No unified diff hunks detected; reviewing raw input as plain text."
            state.warnings.append(warn_msg)
            yield make_event("warning", "orchestrator", warn_msg)

    total_lines = max(1, len(target_code.splitlines()))

    # Stage b) Observe using deterministic tools
    if state.is_cancelled():
        return
    call_evt, res_evt, metrics_res = _emit_tool(
        "orchestrator",
        "get_code_metrics",
        {"code": target_code, "language": target_language},
        state,
    )
    yield call_evt
    yield res_evt
    metrics: dict[str, Any] = metrics_res.get("result") or {}

    call_evt, res_evt, chunk_res = _emit_tool(
        "orchestrator",
        "chunk_code",
        {"code": target_code, "language": target_language},
        state,
    )
    yield call_evt
    yield res_evt
    all_chunks: list[dict[str, Any]] = chunk_res.get("result") or [
        {"start_line": 1, "end_line": total_lines, "text": target_code, "label": "module"}
    ]
    if len(all_chunks) > cfg.max_chunks_reviewed:
        warn_msg = (
            f"Code produced {len(all_chunks)} chunks; capping review to first "
            f"{cfg.max_chunks_reviewed} chunks (MAX_CHUNKS_REVIEWED)."
        )
        state.warnings.append(warn_msg)
        yield make_event("warning", "orchestrator", warn_msg)
    chunks = all_chunks[: cfg.max_chunks_reviewed]

    call_evt, res_evt, ruff_res = _emit_tool(
        "orchestrator",
        "run_ruff",
        {"code": target_code, "filename": target_filename, "language": target_language},
        state,
    )
    yield call_evt
    yield res_evt
    static_findings: list[Finding] = [
        Finding.model_validate(item) for item in (ruff_res.get("result") or [])
    ]

    call_evt, res_evt, bandit_res = _emit_tool(
        "orchestrator",
        "run_bandit",
        {"code": target_code, "filename": target_filename, "language": target_language},
        state,
    )
    yield call_evt
    yield res_evt
    bandit_findings = [
        Finding.model_validate(item) for item in (bandit_res.get("result") or [])
    ]
    seen_syntax = {
        (f.line_start, f.title) for f in static_findings if f.title.startswith("SyntaxError:")
    }
    for item in bandit_findings:
        if item.title.startswith("SyntaxError:") and (item.line_start, item.title) in seen_syntax:
            continue
        static_findings.append(item)

    # Stage c) Plan (LLM call 1)
    if state.is_cancelled():
        return
    plan: ReviewPlan
    if state.budget_exhausted() or state.review_timed_out():
        reason = "Budget or timeout reached before planning; running fallback specialists."
        state.warnings.append(reason)
        state.mark_agent_failed("planner")
        yield make_event("warning", "planner", reason)
        plan = _fallback_plan(chunks, reason)
    else:
        plan_system, plan_prompt = build_planner_prompts(
            filename=target_filename,
            language=target_language,
            mode=request.mode,
            metrics=metrics,
            chunks=chunks,
            static_findings=[f.model_dump() for f in static_findings],
        )
        state.llm_calls_used += 1
        state.llm_attempts += 1
        buffered_warnings: list[AgentEvent] = []
        try:
            plan = state.call_llm_json(
                agent="planner",
                llm_client=client,
                system=plan_system,
                prompt=plan_prompt,
                schema=ReviewPlan,
                buffered_events=buffered_warnings,
            )
            for w_evt in buffered_warnings:
                yield w_evt
            state.llm_successes += 1
            if not plan.specialists:
                raise ValueError("Planner returned an empty specialist list.")
        except LLMCancelledError:
            return
        except (LLMError, Exception) as exc:
            for w_evt in buffered_warnings:
                yield w_evt
            state.mark_agent_failed("planner")
            warn_msg = f"Planner failed ({exc}); falling back to all four specialists."
            state.warnings.append(warn_msg)
            yield make_event("warning", "planner", warn_msg)
            plan = _fallback_plan(chunks, "Fallback: running all specialist reviewers.")

    valid_chunk_indices = [
        idx for idx in plan.chunk_indices if 0 <= idx < len(chunks)
    ]
    if not valid_chunk_indices:
        valid_chunk_indices = list(range(len(chunks)))
    selected_chunks = [chunks[idx] for idx in valid_chunk_indices]

    selected_specialists: list[Category] = []
    for cat in plan.specialists:
        if cat not in selected_specialists:
            selected_specialists.append(cat)

    yield make_event(
        "thinking",
        "planner",
        truncate_thinking(plan.reasoning),
    )
    yield make_event(
        "plan",
        "planner",
        f"Planned {len(selected_specialists)} specialist(s) across {len(selected_chunks)} chunk(s).",
        data={
            "specialists": selected_specialists,
            "chunk_indices": valid_chunk_indices,
            "reasons": [r.model_dump() for r in plan.reasons],
            "reasoning": plan.reasoning,
        },
    )

    # Stage d) Specialists
    llm_findings: list[Finding] = []
    for idx, category in enumerate(selected_specialists):
        if state.is_cancelled():
            return
        if state.budget_exhausted():
            warn_msg = (
                f"LLM call budget ({state.max_llm_calls}) reached; stopping specialist execution early."
            )
            state.warnings.append(warn_msg)
            for skipped_cat in selected_specialists[idx:]:
                state.mark_agent_failed(skipped_cat)
            yield make_event("warning", "orchestrator", warn_msg)
            break
        if state.review_timed_out():
            warn_msg = f"Total review timeout ({state.review_timeout_seconds}s) reached; moving to verification."
            state.warnings.append(warn_msg)
            for skipped_cat in selected_specialists[idx:]:
                state.mark_agent_failed(skipped_cat)
            yield make_event("warning", "orchestrator", warn_msg)
            break

        yield from run_specialist(
            category=category,
            filename=target_filename,
            language=target_language,
            chunks=selected_chunks,
            static_findings=static_findings,
            llm_client=client,
            state=state,
            collected_findings=llm_findings,
        )

    llm_unavailable = state.llm_attempts > 0 and state.llm_successes == 0
    if llm_unavailable:
        warn_msg = (
            "LLM review was unavailable for all agent calls; returning static-analysis findings only."
        )
        if warn_msg not in state.warnings:
            state.warnings.append(warn_msg)
        yield make_event("warning", "orchestrator", warn_msg)

    # Stage e) Verifier
    if state.is_cancelled():
        return
    all_candidates = [*static_findings, *llm_findings]
    verified_findings: list[Finding] = []
    summary_holder: list[str] = []

    yield from run_verifier(
        filename=target_filename,
        total_lines=total_lines,
        metrics=metrics,
        candidate_findings=all_candidates,
        llm_client=client,
        state=state,
        verified_out=verified_findings,
        summary_out=summary_holder,
    )

    # Stage f) Deterministic code validation
    final_findings, dropped_oob = validate_and_finalize_findings(
        verified_findings, total_lines=total_lines
    )
    if dropped_oob > 0:
        warn_msg = (
            f"Dropped {dropped_oob} finding(s) whose line numbers fell outside 1..{total_lines}."
        )
        state.warnings.append(warn_msg)
        yield make_event("warning", "validator", warn_msg)

    counts_by_severity, counts_by_category = compute_counts(final_findings)
    base_summary = summary_holder[0] if summary_holder else "Review completed."
    degraded = len(state.failed_agents) > 0
    summary = (
        _build_degraded_summary(state.failed_agents, base_summary, llm_unavailable)
        if degraded
        else base_summary
    )

    total_duration_ms = int((time.monotonic() - state.start_time) * 1000)
    result = ReviewResult(
        findings=final_findings,
        summary=summary,
        counts_by_severity=counts_by_severity,
        counts_by_category=counts_by_category,
        llm_calls_used=state.llm_calls_used,
        tools_called=state.tools_called,
        duration_ms=total_duration_ms,
        warnings=state.warnings,
        degraded=degraded,
        failed_agents=state.failed_agents,
    )

    yield make_event(
        "done",
        "orchestrator",
        f"Review complete: {len(final_findings)} finding(s) in {total_duration_ms}ms.",
        data=result.model_dump(),
        duration_ms=total_duration_ms,
    )


def run_review_with_trace(
    request: ReviewRequest,
    llm_client: LLMClient | None = None,
    settings: Settings | None = None,
) -> tuple[ReviewResult, list[AgentEvent]]:
    """Consume run_review and return both the final ReviewResult and full event trace."""
    events: list[AgentEvent] = []
    final_result: ReviewResult | None = None
    error_message: str | None = None

    for event in run_review(request, llm_client=llm_client, settings=settings):
        events.append(event)
        if event.type == "done" and event.data is not None:
            final_result = ReviewResult.model_validate(event.data)
        elif event.type == "error":
            error_message = event.message

    if final_result is None:
        raise ValueError(error_message or "Review pipeline terminated without a result.")

    return final_result, events


def run_review_sync(
    request: ReviewRequest,
    llm_client: LLMClient | None = None,
    settings: Settings | None = None,
) -> ReviewResult:
    """Consume run_review and return the final ReviewResult."""
    result, _ = run_review_with_trace(request, llm_client=llm_client, settings=settings)
    return result
