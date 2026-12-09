"""Deterministic evidence verification and line relocation for LLM findings."""

from __future__ import annotations

import re

from app.schemas import Finding

_WS_RE = re.compile(r"\s+")


def normalize_ws(text: str) -> str:
    """Collapse all whitespace runs into single spaces and strip ends."""
    return _WS_RE.sub(" ", (text or "")).strip()


def _find_evidence_occurrences(
    norm_evidence: str,
    lines: list[str],
    line_span: int,
) -> list[tuple[int, int]]:
    """Find all 1-based (start_line, end_line) windows where norm_evidence appears."""
    if not norm_evidence or not lines:
        return []

    total = len(lines)
    span = max(1, min(3, line_span))
    matches: list[tuple[int, int]] = []

    for idx in range(total):
        end_idx = min(total, idx + span)
        window_text = normalize_ws("\n".join(lines[idx:end_idx]))
        if norm_evidence in window_text:
            # Avoid duplicate overlapping matches if a 1-line snippet matches inside 2-line windows
            if matches and matches[-1][0] == idx:
                continue
            matches.append((idx + 1, end_idx))

    if not matches and span > 1:
        # Fallback: check single lines in case evidence was split differently
        for idx, line in enumerate(lines):
            if norm_evidence in normalize_ws(line):
                matches.append((idx + 1, idx + 1))

    return matches


def verify_evidence(
    candidates: list[Finding],
    code: str,
    tolerance: int = 2,
) -> tuple[list[Finding], set[str], list[str], int]:
    """Verify LLM finding evidence against source code before calling the verifier LLM.

    - Static findings (source != 'llm') skip this check and are considered verified.
    - LLM findings must match whitespace-normalized evidence within line_start-2..line_end+2.
    - If found elsewhere in the file exactly once, relocate line_start/line_end.
    - Otherwise drop with reason 'evidence not found'.

    Returns (kept_candidates, verified_ids, dropped_reasons, dropped_count).
    """
    lines = code.splitlines()
    total_lines = max(1, len(lines))

    kept: list[Finding] = []
    verified_ids: set[str] = set()
    dropped_reasons: list[str] = []
    dropped_count = 0

    for item in candidates:
        if item.source != "llm":
            kept.append(item)
            verified_ids.add(item.id)
            continue

        evidence = (item.evidence or "").strip()
        norm_ev = normalize_ws(evidence)
        if not norm_ev:
            dropped_count += 1
            dropped_reasons.append(f"{item.id}: evidence not found")
            continue

        ev_line_count = max(1, min(3, len(evidence.splitlines())))

        if item.line_start is not None:
            w_start = max(1, item.line_start - tolerance)
            w_end = min(total_lines, (item.line_end or item.line_start) + tolerance)
            window_norm = normalize_ws("\n".join(lines[w_start - 1 : w_end]))
            if norm_ev in window_norm:
                kept.append(item)
                verified_ids.add(item.id)
                continue

        # Search entire file for exact unique match
        matches = _find_evidence_occurrences(norm_ev, lines, ev_line_count)
        if len(matches) == 1:
            new_start, new_end = matches[0]
            relocated = item.model_copy(
                update={"line_start": new_start, "line_end": new_end}
            )
            kept.append(relocated)
            verified_ids.add(relocated.id)
            continue

        dropped_count += 1
        dropped_reasons.append(f"{item.id}: evidence not found")

    return kept, verified_ids, dropped_reasons, dropped_count
