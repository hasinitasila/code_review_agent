import ast
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
import logging
import queue
import re
import threading
import time
from typing import Any, Callable, Iterator, Optional
import uuid

from app.agent.events import AgentEvent, make_event, truncate_thinking
from app.agent.prompts import PlanReason, ReviewPlan
from app.agent.specialists import run_specialist
from app.agent.state import ReviewRunState
from app.agent.verifier import (
    compute_counts,
    run_verifier,
    validate_and_finalize_findings,
)
from app.config import Settings, get_settings
from app.context import (
    ProjectContext,
    build_single_file_context,
    get_specialist_context,
)
from app.llm.base import LLMClient
from app.llm.factory import get_llm_client
from app.schemas import Category, Finding, ReviewCoverage, ReviewRequest, ReviewResult
from app.storage import save_run_metrics
from app.tools.analyzers import get_analyzers_for
from app.tools.diff_parser import rebuild_changed_code_with_context
from app.tools.language import resolve_language
from app.tools.registry import call_tool

logger = logging.getLogger(__name__)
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


_IO_PATTERN = re.compile(
    r"\b(?:open|read|write|readline|readlines|requests|httpx|urllib|sqlite3|connect|execute|fetch|fs)\s*[\.(]"
)
_SECURITY_PATTERN = re.compile(
    r"(?:\b(?:open|read|write|requests|httpx|urllib|fetch|socket|subprocess|eval|exec|password|secret|token|api_key|auth)\b|"
    r"os\.(?:system|popen)|SELECT\s+|INSERT\s+|UPDATE\s+|DELETE\s+|execute\s*\()",
    re.IGNORECASE,
)
_COMPLEXITY_PATTERN = re.compile(
    r"\b(?:if|elif|for|while|try|except|with|match|switch|catch|case)\b"
)


def _has_loop_construct(code: str, language: str) -> bool:
    """Return True if code contains a for/while loop (AST for Python, regex fallback otherwise)."""
    if (language or "").lower() == "python":
        try:
            tree = ast.parse(code)
            return any(
                isinstance(node, (ast.For, ast.AsyncFor, ast.While))
                for node in ast.walk(tree)
            )
        except SyntaxError:
            pass
    return bool(re.search(r"\b(for|while)\b", code))


def _has_performance_signals(code: str, language: str) -> bool:
    """Return True when code has loops, comprehensions, or I/O operations."""
    if _has_loop_construct(code, language) or _IO_PATTERN.search(code):
        return True
    if (language or "").lower() == "python":
        try:
            tree = ast.parse(code)
            return any(
                isinstance(
                    node,
                    (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp),
                )
                for node in ast.walk(tree)
            )
        except SyntaxError:
            pass
    return bool(re.search(r"\.(?:map|filter|reduce)\s*\(", code))


def _chunk_has_finding(
    chunk: dict[str, Any],
    findings: list[Finding],
    category: Category | None = None,
) -> int:
    start = int(chunk.get("start_line") or 1)
    end = int(chunk.get("end_line") or start)
    count = 0
    for f in findings:
        if category is not None and f.category != category:
            continue
        if f.line_start is None or start <= f.line_start <= end:
            count += 1
    return count


def prioritize_chunks(
    chunks: list[dict[str, Any]],
    static_findings: list[Finding],
    max_chunks: int,
) -> list[dict[str, Any]]:
    """Select up to max_chunks prioritizing static findings and complexity, preserving line order."""
    if len(chunks) <= max_chunks:
        return list(chunks)

    scored: list[tuple[tuple[int, int, int], int, dict[str, Any]]] = []
    for idx, chunk in enumerate(chunks):
        static_cnt = _chunk_has_finding(chunk, static_findings)
        text = chunk.get("text") or ""
        complexity = len(_COMPLEXITY_PATTERN.findall(text))
        line_span = max(1, int(chunk.get("end_line") or 1) - int(chunk.get("start_line") or 1) + 1)
        scored.append(((static_cnt, complexity, line_span), idx, chunk))

    scored.sort(key=lambda item: (-item[0][0], -item[0][1], -item[0][2], item[1]))
    chosen = scored[:max_chunks]
    chosen.sort(key=lambda item: int(item[2].get("start_line") or 0))
    return [item[2] for item in chosen]


def select_chunks_for_category(
    category: Category,
    chunks: list[dict[str, Any]],
    static_findings: list[Finding],
    language: str,
) -> list[dict[str, Any]]:
    """Route relevant chunks to each specialist category, falling back to all chunks if empty."""
    if category == "bug" or len(chunks) <= 1:
        return list(chunks)

    if category == "security":
        selected = [
            c
            for c in chunks
            if _SECURITY_PATTERN.search(c.get("text") or "")
            or _chunk_has_finding(c, static_findings, category="security") > 0
        ]
    elif category == "performance":
        selected = [
            c
            for c in chunks
            if _has_performance_signals(c.get("text") or "", language)
            or _chunk_has_finding(c, static_findings, category="performance") > 0
        ]
    elif category == "style":
        selected = [
            c
            for c in chunks
            if _chunk_has_finding(c, static_findings, category="style") > 0
        ]
    else:
        selected = list(chunks)

    return selected or list(chunks)


def plan_review(
    metrics: dict[str, Any],
    chunks: list[dict[str, Any]],
    static_findings: list[Finding],
    language: str,
) -> ReviewPlan:
    """Deterministically plan specialist reviewers and chunk indices without an LLM call."""
    specialists: list[Category] = ["bug", "security"]
    reasons: list[PlanReason] = [
        PlanReason(
            target="bug",
            reason="Always check control flow, edge cases, and resource handling.",
        ),
        PlanReason(
            target="security",
            reason="Always audit input handling, secrets, and dangerous sinks.",
        ),
    ]

    combined_text = "\n".join(c.get("text") or "" for c in chunks)
    if _has_performance_signals(combined_text, language):
        specialists.append("performance")
        reasons.append(
            PlanReason(
                target="performance",
                reason="Detected loops, comprehensions, or I/O operations.",
            )
        )

    if any(f.category == "style" for f in static_findings):
        specialists.append("style")
        reasons.append(
            PlanReason(
                target="style",
                reason="Static analysis reported style findings to verify.",
            )
        )

    fn_count = metrics.get("function_count", 0)
    return ReviewPlan(
        specialists=specialists,
        chunk_indices=list(range(len(chunks))),
        reasons=reasons,
        reasoning=(
            f"Deterministic plan for {language} ({fn_count} function(s), "
            f"{len(chunks)} chunk(s)): running {', '.join(specialists)}."
        ),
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


def _compute_est_cost(
    call_records: list[dict[str, Any]],
    cfg: Settings,
) -> float | None:
    if (
        cfg.llm_price_input_per_mtok is None
        or cfg.llm_price_output_per_mtok is None
    ):
        return None
    has_tokens = any(
        rec.get("input_tokens") is not None or rec.get("output_tokens") is not None
        for rec in call_records
    )
    if not has_tokens:
        return None
    total_in = sum(int(rec.get("input_tokens") or 0) for rec in call_records)
    total_out = sum(int(rec.get("output_tokens") or 0) for rec in call_records)
    return round(
        (total_in * cfg.llm_price_input_per_mtok + total_out * cfg.llm_price_output_per_mtok)
        / 1_000_000.0,
        8,
    )


def run_review(
    request: ReviewRequest,
    llm_client: LLMClient | None = None,
    settings: Settings | None = None,
    cancel_event: threading.Event | None = None,
    live_event_sink: Optional[Callable[[AgentEvent], None]] = None,
    max_llm_calls_override: Optional[int] = None,
    project_context: Optional[ProjectContext] = None,
) -> Iterator[AgentEvent]:
    """Execute the full agentic code review pipeline and yield AgentEvent steps."""
    cfg = settings or get_settings()
    client = llm_client or get_llm_client(cfg)
    run_id = uuid.uuid4().hex
    started_at = datetime.now(timezone.utc).isoformat()
    effective_max_calls = (
        min(cfg.max_llm_calls_per_review, max(0, max_llm_calls_override))
        if max_llm_calls_override is not None
        else cfg.max_llm_calls_per_review
    )
    state = ReviewRunState(
        start_time=time.monotonic(),
        max_llm_calls=effective_max_calls,
        agent_timeout_seconds=cfg.agent_timeout_seconds,
        review_timeout_seconds=cfg.review_timeout_seconds,
        llm_max_retries=cfg.llm_max_retries,
        llm_retry_base_seconds=cfg.llm_retry_base_seconds,
        max_concurrent_llm_calls=cfg.specialist_concurrency,
        cancel_event=cancel_event,
        live_event_sink=live_event_sink,
        run_id=run_id,
        language=request.language or "python",
    )

    target_filename = request.filename or "snippet.py"
    target_language = request.language or "python"
    chunks_total = 0
    chunks_reviewed = 0
    findings_candidates = 0
    findings_retained = 0
    findings_merged = 0
    findings_rejected = 0
    run_status = "completed"
    run_degraded = False

    try:
        yield make_event(
            "started",
            "orchestrator",
            f"Starting {request.mode} review using {client.provider_name} ({client.model_name}).",
            data={
                "run_id": run_id,
                "mode": request.mode,
                "filename": request.filename,
                "provider": client.provider_name,
                "model": client.model_name,
            },
        )

        # Stage a) Prepare input and enforce MAX_CODE_CHARS
        if len(request.code) > cfg.max_code_chars:
            run_status = "error"
            msg = (
                f"Input exceeds MAX_CODE_CHARS limit ({len(request.code)} > {cfg.max_code_chars} characters). "
                "Please submit a smaller snippet or diff."
            )
            yield make_event("error", "orchestrator", msg)
            return

        target_filename = request.filename or "snippet.py"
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
                state.add_warning(warn_msg)
                yield make_event("warning", "orchestrator", warn_msg)

        target_language = resolve_language(
            filename=target_filename,
            code=target_code,
            explicit_language=request.language,
        )
        state.language = target_language
        yield make_event(
            "thinking",
            "orchestrator",
            f"Detected language: {target_language} ({target_filename}).",
            data={"detected_language": target_language},
        )

        active_ctx = project_context or build_single_file_context(
            target_code,
            filename=target_filename,
            language=target_language,
            context_max_chars=cfg.context_max_chars,
        )
        specialist_context = get_specialist_context(
            active_ctx,
            target_filename,
            max_chars=cfg.context_max_chars,
        )
        yield make_event(
            "thinking",
            "orchestrator",
            f"Built project context ({len(active_ctx.file_tree)} file(s)).",
            data={
                "role": active_ctx.roles.get(target_filename, "util"),
                "is_batch": active_ctx.is_batch,
            },
        )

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
        chunks_total = len(all_chunks)

        analyzers = get_analyzers_for(target_language, settings=cfg)
        static_findings: list[Finding] = []
        seen_syntax: set[tuple[int | None, str]] = set()
        analyzer_statuses: list[dict[str, str]] = []

        for analyzer in analyzers:
            state.record_tool(analyzer.tool_name)
            yield make_event(
                "tool_call",
                "orchestrator",
                f"Running tool {analyzer.tool_name}.",
                data={"tool": analyzer.tool_name, "analyzer": analyzer.name},
            )
            t0 = time.monotonic()
            raw_findings = analyzer.run(target_code, filename=target_filename)
            duration_ms = int((time.monotonic() - t0) * 1000)
            analyzer_warnings = getattr(analyzer, "last_warnings", []) or []

            if analyzer_warnings:
                for warn_msg in analyzer_warnings:
                    state.add_warning(warn_msg)
                    yield make_event("warning", "orchestrator", warn_msg)
                analyzer_statuses.append(
                    {
                        "name": analyzer.name,
                        "status": "skipped",
                        "reason": analyzer_warnings[0],
                    }
                )
                yield make_event(
                    "tool_result",
                    "orchestrator",
                    f"Tool {analyzer.tool_name} skipped: {analyzer_warnings[0]}",
                    data={
                        "tool": analyzer.tool_name,
                        "ok": False,
                        "analyzer": analyzer.name,
                        "status": "skipped",
                        "reason": analyzer_warnings[0],
                    },
                    duration_ms=duration_ms,
                )
                continue

            analyzer_statuses.append({"name": analyzer.name, "status": "ran", "reason": ""})
            for item in raw_findings:
                if item.title.startswith("SyntaxError:"):
                    key = (item.line_start, item.title)
                    if key in seen_syntax:
                        continue
                    seen_syntax.add(key)
                static_findings.append(item)

            yield make_event(
                "tool_result",
                "orchestrator",
                f"Tool {analyzer.tool_name} completed ({len(raw_findings)} finding(s)).",
                data={
                    "tool": analyzer.tool_name,
                    "ok": True,
                    "analyzer": analyzer.name,
                    "status": "ran",
                },
                duration_ms=duration_ms,
            )

        if not analyzers:
            analyzer_statuses.append(
                {
                    "name": "static",
                    "status": "skipped",
                    "reason": f"No static analyzers configured for '{target_language}'.",
                }
            )

        # Prioritize chunks using static findings + complexity when truncated
        chunks = prioritize_chunks(all_chunks, static_findings, cfg.max_chunks_reviewed)
        if len(all_chunks) > cfg.max_chunks_reviewed:
            warn_msg = (
                f"Code produced {len(all_chunks)} chunks; prioritized top "
                f"{len(chunks)} chunks (MAX_CHUNKS_REVIEWED)."
            )
            state.add_warning(warn_msg)
            yield make_event("warning", "orchestrator", warn_msg)

        # Stage c) Deterministic plan (no LLM call)
        if state.is_cancelled():
            return
        plan = plan_review(metrics, chunks, static_findings, target_language)

        valid_chunk_indices = [
            idx for idx in plan.chunk_indices if 0 <= idx < len(chunks)
        ]
        if not valid_chunk_indices:
            valid_chunk_indices = list(range(len(chunks)))
        selected_chunks = [chunks[idx] for idx in valid_chunk_indices]
        chunks_reviewed = len(selected_chunks)

        selected_specialists: list[Category] = []
        for cat in plan.specialists:
            if cat not in selected_specialists:
                selected_specialists.append(cat)

        routed_chunks: dict[Category, list[dict[str, Any]]] = {
            cat: select_chunks_for_category(cat, selected_chunks, static_findings, target_language)
            for cat in selected_specialists
        }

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

        # Stage d) Specialists (sequential when concurrency == 1, bounded pool otherwise)
        llm_findings: list[Finding] = []
        if cfg.specialist_concurrency <= 1 or len(selected_specialists) <= 1:
            for idx, category in enumerate(selected_specialists):
                if state.is_cancelled():
                    return
                if state.budget_exhausted():
                    warn_msg = (
                        f"LLM call budget ({state.max_llm_calls}) reached; stopping specialist execution early."
                    )
                    state.add_warning(warn_msg)
                    for skipped_cat in selected_specialists[idx:]:
                        state.mark_agent_failed(skipped_cat)
                    yield make_event("warning", "orchestrator", warn_msg)
                    break
                if state.review_timed_out():
                    warn_msg = f"Total review timeout ({state.review_timeout_seconds}s) reached; moving to verification."
                    state.add_warning(warn_msg)
                    for skipped_cat in selected_specialists[idx:]:
                        state.mark_agent_failed(skipped_cat)
                    yield make_event("warning", "orchestrator", warn_msg)
                    break

                yield from run_specialist(
                    category=category,
                    filename=target_filename,
                    language=target_language,
                    chunks=routed_chunks[category],
                    static_findings=static_findings,
                    llm_client=client,
                    state=state,
                    collected_findings=llm_findings,
                    context_block=specialist_context,
                )
        else:
            event_queue: queue.Queue[AgentEvent] = queue.Queue()
            findings_lock = threading.Lock()
            stagger = max(0.0, float(cfg.specialist_stagger_seconds))

            def _specialist_worker(worker_idx: int, category: Category) -> None:
                if worker_idx > 0 and stagger > 0:
                    delay = worker_idx * stagger
                    if state.cancel_event is not None:
                        if state.cancel_event.wait(timeout=delay):
                            return
                    else:
                        time.sleep(delay)
                if state.is_cancelled() or state.review_timed_out():
                    return

                local_findings: list[Finding] = []
                try:
                    for evt in run_specialist(
                        category=category,
                        filename=target_filename,
                        language=target_language,
                        chunks=routed_chunks[category],
                        static_findings=static_findings,
                        llm_client=client,
                        state=state,
                        collected_findings=local_findings,
                        context_block=specialist_context,
                    ):
                        event_queue.put(evt)
                        if state.is_cancelled():
                            break
                except Exception as exc:
                    state.mark_agent_failed(category)
                    warn_msg = f"{category}_specialist crashed ({exc}); continuing."
                    state.add_warning(warn_msg)
                    event_queue.put(make_event("warning", f"{category}_specialist", warn_msg))
                finally:
                    if local_findings:
                        with findings_lock:
                            llm_findings.extend(local_findings)

            max_workers = min(cfg.specialist_concurrency, len(selected_specialists))
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures: list[Future[None]] = [
                    executor.submit(_specialist_worker, idx, cat)
                    for idx, cat in enumerate(selected_specialists)
                ]
                while any(not fut.done() for fut in futures):
                    if state.is_cancelled():
                        for fut in futures:
                            fut.cancel()
                        return
                    try:
                        evt = event_queue.get(timeout=0.05)
                        yield evt
                    except queue.Empty:
                        continue
                while not event_queue.empty():
                    yield event_queue.get_nowait()

        llm_unavailable = state.llm_attempts > 0 and state.llm_successes == 0
        if llm_unavailable:
            warn_msg = (
                "LLM review was unavailable for all agent calls; returning static-analysis findings only."
            )
            if warn_msg not in state.warnings:
                state.add_warning(warn_msg)
            yield make_event("warning", "orchestrator", warn_msg)

        # Stage e) Verifier
        if state.is_cancelled():
            return
        all_candidates = [*static_findings, *llm_findings]
        findings_candidates = len(all_candidates)
        verified_findings: list[Finding] = []
        uncertain_findings: list[Finding] = []
        summary_holder: list[str] = []

        for evt in run_verifier(
            filename=target_filename,
            total_lines=total_lines,
            metrics=metrics,
            candidate_findings=all_candidates,
            llm_client=client,
            state=state,
            verified_out=verified_findings,
            summary_out=summary_holder,
            code=target_code,
            language=target_language,
            uncertain_out=uncertain_findings,
            project_context=active_ctx,
            context_max_chars=cfg.context_max_chars,
        ):
            if evt.type == "verify" and evt.data:
                findings_merged = int(evt.data.get("merged_count") or 0)
                findings_rejected = int(evt.data.get("dropped_count") or 0)
            yield evt

        # Stage f) Deterministic code validation
        final_findings, dropped_oob = validate_and_finalize_findings(
            verified_findings, total_lines=total_lines
        )
        final_uncertain, _ = validate_and_finalize_findings(
            uncertain_findings, total_lines=total_lines
        )
        findings_rejected += dropped_oob
        if dropped_oob > 0:
            warn_msg = (
                f"Dropped {dropped_oob} finding(s) whose line numbers fell outside 1..{total_lines}."
            )
            state.add_warning(warn_msg)
            yield make_event("warning", "validator", warn_msg)

        counts_by_severity, counts_by_category = compute_counts(final_findings)
        base_summary = summary_holder[0] if summary_holder else "Review completed."
        degraded = len(state.failed_agents) > 0
        run_degraded = degraded
        findings_retained = len(final_findings)
        run_status = "degraded" if degraded else "completed"
        summary = (
            _build_degraded_summary(state.failed_agents, base_summary, llm_unavailable)
            if degraded
            else base_summary
        )

        coverage = ReviewCoverage(
            chunks_total=chunks_total,
            chunks_reviewed=chunks_reviewed,
            chars_total=len(target_code),
            chars_reviewed=sum(len(c.get("text") or "") for c in selected_chunks),
            truncated=chunks_reviewed < chunks_total,
        )

        total_duration_ms = int((time.monotonic() - state.start_time) * 1000)
        result = ReviewResult(
            findings=final_findings,
            uncertain_findings=final_uncertain,
            summary=summary,
            counts_by_severity=counts_by_severity,
            counts_by_category=counts_by_category,
            llm_calls_used=state.llm_calls_used,
            tools_called=state.tools_called,
            duration_ms=total_duration_ms,
            warnings=state.warnings,
            degraded=degraded,
            failed_agents=state.failed_agents,
            run_id=run_id,
            coverage=coverage,
        )

        yield make_event(
            "done",
            "orchestrator",
            f"Review complete: {len(final_findings)} finding(s) in {total_duration_ms}ms.",
            data=result.model_dump(),
            duration_ms=total_duration_ms,
        )
    except Exception:
        run_status = "error"
        raise
    finally:
        if state.is_cancelled() and run_status == "completed":
            run_status = "cancelled"
        final_duration_ms = int((time.monotonic() - state.start_time) * 1000)
        try:
            save_run_metrics(
                run_id=run_id,
                started_at=started_at,
                filename=target_filename,
                language=target_language,
                mode=request.mode,
                model=client.model_name,
                status=run_status,
                degraded=run_degraded,
                duration_ms=final_duration_ms,
                llm_calls=state.llm_calls_used,
                chunks_total=chunks_total,
                chunks_reviewed=chunks_reviewed,
                findings_candidates=findings_candidates,
                findings_retained=findings_retained,
                findings_merged=findings_merged,
                findings_rejected=findings_rejected,
                est_cost=_compute_est_cost(state.llm_call_records, cfg),
                call_records=list(state.llm_call_records),
            )
        except Exception as exc:
            logger.warning(
                "Failed to persist review run metrics (%s)",
                type(exc).__name__,
            )


def run_review_with_trace(
    request: ReviewRequest,
    llm_client: LLMClient | None = None,
    settings: Settings | None = None,
    project_context: Optional[ProjectContext] = None,
) -> tuple[ReviewResult, list[AgentEvent]]:
    """Consume run_review and return both the final ReviewResult and full event trace."""
    events: list[AgentEvent] = []
    final_result: ReviewResult | None = None
    error_message: str | None = None

    for event in run_review(
        request,
        llm_client=llm_client,
        settings=settings,
        project_context=project_context,
    ):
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
