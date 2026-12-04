from collections import Counter
import time
from typing import Iterator

from app.agent.dedup import (
    SEVERITY_ORDER,
    merge_duplicate_findings,
    merge_finding_sources,
)
from app.agent.events import AgentEvent, make_event
from app.agent.prompts import VerifierOutput, build_verifier_prompts
from app.agent.state import ReviewRunState
from app.llm.base import LLMCancelledError, LLMClient, LLMError
from app.schemas import Finding


def validate_and_finalize_findings(
    findings: list[Finding],
    total_lines: int,
) -> tuple[list[Finding], int]:
    """Enforce valid file line bounds, stable IDs, and deterministic severity/line sorting."""
    valid_findings: list[Finding] = []
    dropped_out_of_range = 0
    max_line = max(1, total_lines)

    for item in findings:
        line_start = item.line_start
        line_end = item.line_end

        if line_start is not None:
            if line_start < 1 or line_start > max_line:
                dropped_out_of_range += 1
                continue
            if line_end is not None:
                if line_end < line_start:
                    line_end = line_start
                elif line_end > max_line:
                    line_end = max_line
            else:
                line_end = line_start
        elif line_end is not None:
            if line_end < 1 or line_end > max_line:
                line_end = None

        valid_findings.append(
            item.model_copy(update={"line_start": line_start, "line_end": line_end})
        )

    valid_findings.sort(
        key=lambda f: (
            SEVERITY_ORDER.get(f.severity, 99),
            f.line_start if f.line_start is not None else 10**9,
            f.category,
            f.title,
        )
    )

    finalized = [
        item.model_copy(update={"id": f"finding-{idx:03d}"})
        for idx, item in enumerate(valid_findings, start=1)
    ]
    return finalized, dropped_out_of_range


def compute_counts(findings: list[Finding]) -> tuple[dict[str, int], dict[str, int]]:
    """Compute counts grouped by severity and by category."""
    severity_counts = dict(Counter(item.severity for item in findings))
    category_counts = dict(Counter(item.category for item in findings))
    return severity_counts, category_counts


def run_verifier(
    filename: str,
    total_lines: int,
    metrics: dict,
    candidate_findings: list[Finding],
    llm_client: LLMClient,
    state: ReviewRunState,
    verified_out: list[Finding],
    summary_out: list[str],
) -> Iterator[AgentEvent]:
    """Verify, deduplicate, and summarize all candidate findings."""
    t0 = time.monotonic()
    yield make_event(
        "agent_start",
        "verifier",
        f"Verifying {len(candidate_findings)} candidate finding(s).",
    )

    merged_count = 0
    dropped_count = 0
    dropped_reasons: list[str] = []
    result_findings: list[Finding] = list(candidate_findings)
    summary_text = ""

    if state.is_cancelled():
        return

    if not candidate_findings:
        summary_text = (
            f"Reviewed {filename} ({total_lines} lines) with static analysis and specialist agents. "
            "No actionable bugs, security risks, performance hotspots, or style issues were detected."
        )
    elif state.budget_exhausted() or state.review_timed_out():
        reason = (
            f"LLM call budget ({state.max_llm_calls}) reached"
            if state.budget_exhausted()
            else f"review timeout ({state.review_timeout_seconds}s) reached"
        )
        warn_msg = f"Verifier LLM skipped ({reason}); applying deterministic deduplication."
        state.warnings.append(warn_msg)
        state.mark_agent_failed("verifier")
        yield make_event("warning", "verifier", warn_msg)
        result_findings, merged_count = merge_duplicate_findings(candidate_findings)
        summary_text = (
            f"Reviewed {filename} ({total_lines} lines) and retained {len(result_findings)} verified finding(s) "
            f"after deterministic deduplication ({merged_count} duplicate(s) merged)."
        )
    else:
        state.llm_calls_used += 1
        state.llm_attempts += 1
        system, prompt = build_verifier_prompts(
            filename=filename,
            total_lines=total_lines,
            metrics=metrics,
            candidate_findings=[item.model_dump() for item in candidate_findings],
        )
        buffered_warnings: list[AgentEvent] = []
        try:
            verdict = state.call_llm_json(
                agent="verifier",
                llm_client=llm_client,
                system=system,
                prompt=prompt,
                schema=VerifierOutput,
                buffered_events=buffered_warnings,
            )
            for w_evt in buffered_warnings:
                yield w_evt
            state.llm_successes += 1
            raw_verified = [
                Finding(
                    id=item.id or f"verified-{idx}",
                    category=item.category,
                    severity=item.severity,
                    title=item.title,
                    description=item.description,
                    line_start=item.line_start,
                    line_end=item.line_end,
                    suggestion=item.suggestion,
                    fixed_code=item.fixed_code,
                    source=item.source,
                )
                for idx, item in enumerate(verdict.findings, start=1)
            ]
            result_findings, extra_merged = merge_duplicate_findings(raw_verified)
            merged_count = max(verdict.merged_count, 0) + extra_merged
            dropped_count = max(verdict.dropped_count, 0)
            dropped_reasons = verdict.dropped_reasons
            summary_text = verdict.summary.strip()
        except LLMCancelledError:
            return
        except (LLMError, Exception) as exc:
            for w_evt in buffered_warnings:
                yield w_evt
            state.mark_agent_failed("verifier")
            warn_msg = (
                f"Verifier LLM failed ({exc}); falling back to deterministic deduplication."
            )
            state.warnings.append(warn_msg)
            yield make_event("warning", "verifier", warn_msg)
            result_findings, merged_count = merge_duplicate_findings(candidate_findings)
            summary_text = (
                f"Reviewed {filename} ({total_lines} lines) and retained {len(result_findings)} finding(s) "
                f"after merging {merged_count} duplicate(s)."
            )

    verified_out.extend(result_findings)
    summary_out.append(summary_text)

    duration_ms = int((time.monotonic() - t0) * 1000)
    yield make_event(
        "verify",
        "verifier",
        f"Verifier merged {merged_count} duplicate(s) and dropped {dropped_count} false positive(s).",
        data={
            "merged_count": merged_count,
            "dropped_count": dropped_count,
            "dropped_reasons": dropped_reasons,
            "remaining_count": len(result_findings),
        },
        duration_ms=duration_ms,
    )
    yield make_event(
        "agent_done",
        "verifier",
        f"Verification complete ({len(result_findings)} finding(s) retained).",
        duration_ms=duration_ms,
    )
