import time
from typing import Iterator

from app.agent.events import AgentEvent, make_event, truncate_thinking
from app.agent.prompts import SpecialistTurn, build_specialist_prompts
from app.agent.state import ReviewRunState
from app.llm.base import LLMCancelledError, LLMClient, LLMError
from app.schemas import Category, Finding
from app.tools.registry import call_tool

MAX_TOOL_CALLS_PER_SPECIALIST = 2
ALLOWED_SPECIALIST_TOOLS = {"get_code_metrics"}


def run_specialist(
    category: Category,
    filename: str,
    language: str,
    chunks: list[dict],
    static_findings: list[Finding],
    llm_client: LLMClient,
    state: ReviewRunState,
    collected_findings: list[Finding],
    context_block: str = "",
) -> Iterator[AgentEvent]:
    """Run one specialist reviewer agent with a bounded tool loop."""
    agent_name = f"{category}_specialist"
    agent_start = time.monotonic()
    yield make_event(
        "agent_start",
        agent_name,
        f"Starting {category} review across {len(chunks)} chunk(s).",
        data={"category": category, "chunks_count": len(chunks)},
    )

    chunk_ranges = [
        (int(c.get("start_line") or 1), int(c.get("end_line") or c.get("start_line") or 1))
        for c in chunks
    ]

    def _in_chunk_ranges(line_no: int | None) -> bool:
        if line_no is None or not chunk_ranges:
            return True
        return any(start <= line_no <= end for start, end in chunk_ranges)

    category_static = [
        {
            "line_start": item.line_start,
            "line_end": item.line_end,
            "severity": item.severity,
            "title": item.title,
            "source": item.source,
        }
        for item in static_findings
        if item.category == category and _in_chunk_ranges(item.line_start)
    ]
    tool_observations: list[dict] = []
    tool_calls_done = 0
    specialist_findings: list[Finding] = []
    max_turns = MAX_TOOL_CALLS_PER_SPECIALIST + 1

    for turn_idx in range(max_turns):
        if state.is_cancelled():
            return

        if state.review_timed_out():
            msg = f"Review timeout ({state.review_timeout_seconds}s) reached during {agent_name}."
            state.warnings.append(msg)
            state.mark_agent_failed(category)
            yield make_event("warning", agent_name, msg)
            break

        if (time.monotonic() - agent_start) >= state.agent_timeout_seconds:
            msg = f"{agent_name} exceeded per-agent timeout ({state.agent_timeout_seconds}s)."
            state.warnings.append(msg)
            state.mark_agent_failed(category)
            yield make_event("warning", agent_name, msg)
            break

        if state.budget_exhausted():
            msg = f"LLM call budget ({state.max_llm_calls}) reached; skipping remaining {agent_name} turns."
            state.warnings.append(msg)
            state.mark_agent_failed(category)
            yield make_event("warning", agent_name, msg)
            break

        remaining_tools = MAX_TOOL_CALLS_PER_SPECIALIST - tool_calls_done
        system, prompt = build_specialist_prompts(
            category=category,
            filename=filename,
            language=language,
            chunks=chunks,
            category_static_findings=category_static,
            tool_observations=tool_observations,
            max_tool_calls=MAX_TOOL_CALLS_PER_SPECIALIST,
            remaining_tool_calls=remaining_tools,
            context_block=context_block,
        )

        turn_result: SpecialistTurn | None = None
        last_error: str | None = None

        # Validate with Pydantic and retry once on malformed response or disallowed action
        for attempt in range(2):
            if not state.try_reserve_llm_call():
                break
            call_prompt = prompt
            if attempt == 1 and last_error:
                call_prompt = (
                    f"{prompt}\n\n"
                    f"CORRECTION REQUIRED: Previous output failed validation ({last_error}). "
                    'Return strictly valid JSON with action="final" or action="tool" (allowed tool: get_code_metrics).'
                )
            buffered_warnings: list[AgentEvent] = []
            try:
                candidate = state.call_llm_json(
                    agent=agent_name,
                    llm_client=llm_client,
                    system=system,
                    prompt=call_prompt,
                    schema=SpecialistTurn,
                    buffered_events=buffered_warnings,
                )
                for w_evt in buffered_warnings:
                    yield w_evt
                state.record_llm_success()
            except LLMCancelledError:
                return
            except LLMError as exc:
                for w_evt in buffered_warnings:
                    yield w_evt
                last_error = exc.message
                break
            except Exception as exc:
                for w_evt in buffered_warnings:
                    yield w_evt
                last_error = str(exc)
                if attempt == 0:
                    continue
                break

            if candidate.action == "tool":
                tool_name = (candidate.tool or "").strip()
                if tool_name not in ALLOWED_SPECIALIST_TOOLS:
                    last_error = f"Disallowed tool '{tool_name}'. Only get_code_metrics is allowed."
                    continue
                if tool_calls_done >= MAX_TOOL_CALLS_PER_SPECIALIST:
                    last_error = "Tool call limit reached for this specialist; must return action='final'."
                    continue

            turn_result = candidate
            break

        if turn_result is None:
            state.mark_agent_failed(category)
            warn_msg = (
                f"{agent_name} failed ({last_error or 'budget exhausted'}); continuing with partial results."
            )
            state.add_warning(warn_msg)
            yield make_event("warning", agent_name, warn_msg)
            break

        if turn_result.thinking:
            yield make_event(
                "thinking",
                agent_name,
                truncate_thinking(turn_result.thinking),
            )

        if turn_result.action == "tool" and turn_result.tool:
            tool_name = turn_result.tool.strip()
            raw_args = (
                turn_result.args.model_dump(exclude_none=True)
                if turn_result.args
                else {}
            )
            tool_args = {
                "code": raw_args.get("code") or "\n".join(c["text"] for c in chunks),
                "language": raw_args.get("language") or language,
            }
            tool_calls_done += 1
            state.record_tool(tool_name)
            yield make_event(
                "tool_call",
                agent_name,
                f"Calling tool {tool_name} ({tool_calls_done}/{MAX_TOOL_CALLS_PER_SPECIALIST}).",
                data={"tool": tool_name},
            )
            t0 = time.monotonic()
            tool_res = call_tool(tool_name, tool_args)
            t_ms = int((time.monotonic() - t0) * 1000)
            tool_observations.append({"tool": tool_name, "result": tool_res})
            yield make_event(
                "tool_result",
                agent_name,
                f"Tool {tool_name} {'succeeded' if tool_res.get('ok') else 'failed'}.",
                data={"tool": tool_name, "ok": tool_res.get("ok", False)},
                duration_ms=t_ms,
            )
            continue

        for idx, item in enumerate(turn_result.findings, start=1):
            finding = Finding(
                id=f"{category}-llm-{turn_idx}-{idx}",
                category=category,
                severity=item.severity,
                title=item.title,
                description=item.description,
                line_start=item.line_start,
                line_end=item.line_end or item.line_start,
                suggestion=item.suggestion,
                fixed_code=item.fixed_code,
                source="llm",
                evidence=item.evidence,
                confidence=item.confidence,
                impact=item.impact or None,
                tags=list(item.tags),
            )
            specialist_findings.append(finding)
            yield make_event(
                "finding",
                agent_name,
                f"[{finding.severity.upper()}] L{finding.line_start or '?'}: {finding.title}",
                data=finding.model_dump(),
            )
        break

    collected_findings.extend(specialist_findings)
    duration_ms = int((time.monotonic() - agent_start) * 1000)
    yield make_event(
        "agent_done",
        agent_name,
        f"Finished {category} review with {len(specialist_findings)} finding(s).",
        data={"findings_count": len(specialist_findings)},
        duration_ms=duration_ms,
    )
