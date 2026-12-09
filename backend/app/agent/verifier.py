import ast
from collections import Counter
import time
from typing import Any, Iterator

from app.agent.dedup import (
    SEVERITY_ORDER,
    merge_duplicate_findings,
    merge_two_findings,
)
from app.agent.events import AgentEvent, make_event
from app.agent.evidence import verify_evidence
from app.agent.prompts import VerifierDecisionItem, VerifierOutput, build_verifier_prompts
from app.agent.state import ReviewRunState
from app.context import get_verifier_finding_context
from app.llm.base import LLMCancelledError, LLMClient, LLMError
from app.schemas import Category, Finding, Severity

GATED_CATEGORIES: set[Category] = {"bug", "security"}
GATED_SEVERITIES: set[Severity] = {"critical", "high"}
CONFIRMED_CONFIDENCES: set[str] = {"high", "medium"}
DOWNGRADE_SEVERITY_MAP: dict[Severity, Severity] = {
    "critical": "high",
    "high": "medium",
    "medium": "low",
    "low": "info",
    "info": "info",
}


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


def apply_verifier_decisions(
    candidates: list[Finding],
    decisions: list[VerifierDecisionItem],
) -> tuple[list[Finding], set[str], int, int, list[str]]:
    """Apply VerifierLLM decisions deterministically without inventing findings/fixes."""
    by_id: dict[str, Finding] = {item.id: item for item in candidates}
    decision_map: dict[str, VerifierDecisionItem] = {
        d.id: d for d in decisions if d.id in by_id
    }

    kept_by_id: dict[str, Finding] = {}
    verifier_kept_ids: set[str] = set()
    merged_count = 0
    dropped_count = 0
    dropped_reasons: list[str] = []

    # First pass: keeps and rejects
    for cand in candidates:
        dec = decision_map.get(cand.id)
        if dec is None:
            default_verdict = "confirmed" if cand.source != "llm" else "likely"
            kept_by_id[cand.id] = cand.model_copy(update={"verdict": default_verdict})
            continue

        if dec.decision == "merge_into":
            continue

        if dec.decision == "reject":
            reason_words = " ".join((dec.reason or "").split()[:25])
            # Static findings may be rejected ONLY with a non-empty reason
            if cand.source != "llm" and not reason_words:
                kept_by_id[cand.id] = cand.model_copy(update={"verdict": "confirmed"})
                verifier_kept_ids.add(cand.id)
                continue
            dropped_count += 1
            dropped_reasons.append(
                f"{cand.id}: {reason_words or 'rejected by verifier'}"
            )
            continue

        # keep
        new_sev = dec.severity or cand.severity
        kept_by_id[cand.id] = cand.model_copy(
            update={"severity": new_sev, "verdict": dec.verdict}
        )
        verifier_kept_ids.add(cand.id)

    # Second pass: merge_into
    for cand in candidates:
        dec = decision_map.get(cand.id)
        if dec is None or dec.decision != "merge_into":
            continue
        target_id = dec.merge_target or ""
        if target_id in kept_by_id:
            kept_by_id[target_id] = merge_two_findings(kept_by_id[target_id], cand)
            merged_count += 1
        elif target_id in by_id and target_id not in decision_map:
            kept_by_id[target_id] = merge_two_findings(by_id[target_id], cand)
            merged_count += 1
        else:
            # Target missing/rejected: keep as fallback
            kept_by_id[cand.id] = cand.model_copy(update={"verdict": dec.verdict})
            verifier_kept_ids.add(cand.id)

    ordered = [kept_by_id[c.id] for c in candidates if c.id in kept_by_id]
    return ordered, verifier_kept_ids, merged_count, dropped_count, dropped_reasons


def apply_confidence_gating(
    findings: list[Finding],
    *,
    evidence_verified_ids: set[str],
    verifier_kept_ids: set[str],
) -> tuple[list[Finding], list[Finding]]:
    """Gate critical/high bug/security findings and separate uncertain findings."""
    main_findings: list[Finding] = []
    uncertain_findings: list[Finding] = []

    for item in findings:
        is_static = item.source != "llm"
        ev_ok = is_static or (item.id in evidence_verified_ids)
        kept_ok = is_static or (item.id in verifier_kept_ids)
        conf_ok = is_static or ((item.confidence or "medium") in CONFIRMED_CONFIDENCES)
        verdict = item.verdict or ("confirmed" if is_static else "likely")

        is_confirmed = ev_ok and kept_ok and conf_ok and verdict == "confirmed"

        if verdict == "uncertain":
            uncertain_findings.append(item.model_copy(update={"verdict": "uncertain"}))
            continue

        if item.category in GATED_CATEGORIES and item.severity in GATED_SEVERITIES:
            if is_confirmed:
                main_findings.append(item.model_copy(update={"verdict": "confirmed"}))
            elif (item.confidence == "low") or not ev_ok:
                uncertain_findings.append(
                    item.model_copy(update={"verdict": "uncertain"})
                )
            else:
                downgraded = DOWNGRADE_SEVERITY_MAP[item.severity]
                main_findings.append(
                    item.model_copy(
                        update={
                            "severity": downgraded,
                            "verdict": "likely" if verdict == "confirmed" else verdict,
                        }
                    )
                )
            continue

        main_findings.append(item.model_copy(update={"verdict": verdict}))

    return main_findings, uncertain_findings


def validate_python_fixes(
    findings: list[Finding],
    *,
    code: str,
    language: str,
) -> list[Finding]:
    """Validate Python fixed_code replacements by applying them and running ast.parse."""
    if (language or "").lower() != "python" or not code.strip():
        return findings

    lines = code.splitlines()
    validated: list[Finding] = []
    for item in findings:
        if not item.fixed_code or item.line_start is None:
            validated.append(item)
            continue
        start_idx = max(0, item.line_start - 1)
        end_idx = min(len(lines), item.line_end or item.line_start)
        if start_idx >= len(lines) or end_idx <= start_idx:
            validated.append(item.model_copy(update={"fix_validated": False}))
            continue
        patched = "\n".join(
            [*lines[:start_idx], *item.fixed_code.splitlines(), *lines[end_idx:]]
        )
        try:
            ast.parse(patched)
            is_valid = True
        except SyntaxError:
            is_valid = False
        validated.append(item.model_copy(update={"fix_validated": is_valid}))
    return validated


def run_verifier(
    filename: str,
    total_lines: int,
    metrics: dict,
    candidate_findings: list[Finding],
    llm_client: LLMClient,
    state: ReviewRunState,
    verified_out: list[Finding],
    summary_out: list[str],
    code: str = "",
    language: str = "python",
    uncertain_out: list[Finding] | None = None,
    project_context: Any = None,
    context_max_chars: int = 2500,
) -> Iterator[AgentEvent]:
    """Verify evidence, apply verifier LLM decisions, gate confidence, and validate fixes."""
    t0 = time.monotonic()
    yield make_event(
        "agent_start",
        "verifier",
        f"Verifying {len(candidate_findings)} candidate finding(s).",
    )

    merged_count = 0
    dropped_count = 0
    dropped_reasons: list[str] = []
    result_findings: list[Finding] = []
    uncertain_findings: list[Finding] = []
    summary_text = ""

    if state.is_cancelled():
        return

    # Step 1: Deterministic evidence verification before LLM verifier
    ev_candidates, ev_verified_ids, ev_dropped_reasons, ev_dropped_count = verify_evidence(
        candidate_findings, code
    )
    dropped_count += ev_dropped_count
    dropped_reasons.extend(ev_dropped_reasons)

    if not ev_candidates:
        summary_text = (
            f"Reviewed {filename} ({total_lines} lines) with static analysis and specialist agents. "
            "No actionable bugs, security risks, performance hotspots, or style issues were detected."
        )
    elif not state.try_reserve_llm_call():
        reason = (
            f"LLM call budget ({state.max_llm_calls}) reached"
            if state.budget_exhausted()
            else f"review timeout ({state.review_timeout_seconds}s) reached"
        )
        warn_msg = f"Verifier LLM skipped ({reason}); applying deterministic verification."
        state.add_warning(warn_msg)
        state.mark_agent_failed("verifier")
        yield make_event("warning", "verifier", warn_msg)
        deduped, merged_count = merge_duplicate_findings(ev_candidates)
        result_findings, uncertain_findings = apply_confidence_gating(
            deduped,
            evidence_verified_ids=ev_verified_ids,
            verifier_kept_ids={f.id for f in deduped},
        )
        summary_text = (
            f"Reviewed {filename} ({total_lines} lines) and retained {len(result_findings)} verified finding(s) "
            f"after deterministic deduplication ({merged_count} duplicate(s) merged)."
        )
    else:
        fn_ctx_map: dict[str, str] = {}
        if project_context is not None:
            for item in ev_candidates:
                ctx_str = get_verifier_finding_context(
                    project_context, filename, item.line_start, item.line_end
                )
                if ctx_str:
                    fn_ctx_map[item.id] = ctx_str
        system, prompt = build_verifier_prompts(
            filename=filename,
            total_lines=total_lines,
            metrics=metrics,
            candidate_findings=[item.model_dump() for item in ev_candidates],
            code=code,
            function_context=fn_ctx_map or None,
            context_max_chars=context_max_chars,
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
            state.record_llm_success()

            (
                decided,
                verifier_kept_ids,
                dec_merged,
                dec_dropped,
                dec_reasons,
            ) = apply_verifier_decisions(ev_candidates, verdict.decisions)
            merged_count += dec_merged
            dropped_count += dec_dropped
            dropped_reasons.extend(dec_reasons)

            deduped, extra_merged = merge_duplicate_findings(decided)
            merged_count += extra_merged
            result_findings, uncertain_findings = apply_confidence_gating(
                deduped,
                evidence_verified_ids=ev_verified_ids,
                verifier_kept_ids=verifier_kept_ids,
            )
            summary_text = verdict.summary.strip()
        except LLMCancelledError:
            return
        except (LLMError, ValueError) as exc:
            for w_evt in buffered_warnings:
                yield w_evt
            state.mark_agent_failed("verifier")
            warn_msg = (
                f"Verifier LLM failed ({exc}); falling back to deterministic verification."
            )
            state.add_warning(warn_msg)
            yield make_event("warning", "verifier", warn_msg)
            deduped, merged_count = merge_duplicate_findings(ev_candidates)
            result_findings, uncertain_findings = apply_confidence_gating(
                deduped,
                evidence_verified_ids=ev_verified_ids,
                verifier_kept_ids={f.id for f in deduped},
            )
            summary_text = (
                f"Reviewed {filename} ({total_lines} lines) and retained {len(result_findings)} finding(s) "
                f"after merging {merged_count} duplicate(s)."
            )

    result_findings = validate_python_fixes(
        result_findings, code=code, language=language
    )
    uncertain_findings = validate_python_fixes(
        uncertain_findings, code=code, language=language
    )

    verified_out.extend(result_findings)
    if uncertain_out is not None:
        uncertain_out.extend(uncertain_findings)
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
            "uncertain_count": len(uncertain_findings),
        },
        duration_ms=duration_ms,
    )
    yield make_event(
        "agent_done",
        "verifier",
        f"Verification complete ({len(result_findings)} finding(s) retained).",
        duration_ms=duration_ms,
    )
