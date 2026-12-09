import re

from app.schemas import Finding, FindingSource

SEVERITY_ORDER: dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "info": 4,
}
_SOURCE_ORDER: tuple[str, ...] = ("ruff", "bandit", "llm")

_GENERIC_SUGGESTION_PREFIXES = (
    "replace the insecure pattern",
    "review this security pattern",
    "refactor this loop or expression",
    "address ",
    "check the ",
)
_BOILERPLATE_DESC_RE = re.compile(
    r"^(?:Ruff rule \w+|Bandit B\d+ \(confidence:)",
    flags=re.IGNORECASE,
)
_IDENTIFIER_RE = re.compile(r"(?:`[^`]+`|'[^']+'|\b[a-z_][a-z0-9_]*\(\)|\b[a-z]+_[a-z0-9_]+\b)")


def _has_source(source: str, target: str) -> bool:
    return target in source.split("+")


def _is_generic_suggestion(text: str) -> bool:
    lowered = text.strip().lower()
    return not lowered or lowered.startswith(_GENERIC_SUGGESTION_PREFIXES)


def _pick_better_suggestion(existing: Finding, item: Finding) -> str:
    existing_generic = _is_generic_suggestion(existing.suggestion)
    item_generic = _is_generic_suggestion(item.suggestion)

    if existing_generic and not item_generic:
        return item.suggestion
    if item_generic and not existing_generic:
        return existing.suggestion
    if _has_source(item.source, "llm") and not _has_source(existing.source, "llm"):
        return item.suggestion
    if _has_source(existing.source, "llm") and not _has_source(item.source, "llm"):
        return existing.suggestion
    return item.suggestion if len(item.suggestion) > len(existing.suggestion) else existing.suggestion


def _pick_better_fixed_code(existing: Finding, item: Finding) -> str | None:
    if _has_source(item.source, "llm") and item.fixed_code:
        return item.fixed_code
    if _has_source(existing.source, "llm") and existing.fixed_code:
        return existing.fixed_code
    return existing.fixed_code or item.fixed_code


def _description_specificity_score(finding: Finding) -> tuple[int, int, int]:
    is_boilerplate = 1 if _BOILERPLATE_DESC_RE.match(finding.description.strip()) else 0
    has_identifier = 1 if _IDENTIFIER_RE.search(finding.description) else 0
    is_llm = 1 if _has_source(finding.source, "llm") else 0
    return (1 - is_boilerplate, has_identifier, is_llm * 1000 + len(finding.description))


def _pick_better_description(existing: Finding, item: Finding) -> str:
    return (
        item.description
        if _description_specificity_score(item) > _description_specificity_score(existing)
        else existing.description
    )


def merge_finding_sources(src_a: str, src_b: str) -> FindingSource:
    """Combine two finding source tags into canonical '+ '-joined order (e.g. 'ruff+llm')."""
    parts = set(src_a.split("+")) | set(src_b.split("+"))
    ordered = [src for src in _SOURCE_ORDER if src in parts]
    combined = "+".join(ordered) if ordered else "llm"
    return combined  # type: ignore[return-value]


def merge_two_findings(existing: Finding, item: Finding) -> Finding:
    """Merge two duplicate findings, combining sources and keeping best details/fix."""
    best_severity = (
        item.severity
        if SEVERITY_ORDER[item.severity] < SEVERITY_ORDER[existing.severity]
        else existing.severity
    )
    existing_has_static = _has_source(existing.source, "ruff") or _has_source(
        existing.source, "bandit"
    )
    item_has_static = _has_source(item.source, "ruff") or _has_source(
        item.source, "bandit"
    )
    if existing_has_static:
        better_title = existing.title
    elif item_has_static:
        better_title = item.title
    else:
        better_title = (
            item.title if len(item.title) > len(existing.title) else existing.title
        )

    confidence = existing.confidence or item.confidence
    if existing.confidence and item.confidence:
        order = {"high": 0, "medium": 1, "low": 2}
        confidence = (
            existing.confidence
            if order[existing.confidence] <= order[item.confidence]
            else item.confidence
        )

    merged_tags = list(dict.fromkeys([*(existing.tags or []), *(item.tags or [])]))
    return existing.model_copy(
        update={
            "severity": best_severity,
            "title": better_title,
            "description": _pick_better_description(existing, item),
            "suggestion": _pick_better_suggestion(existing, item),
            "fixed_code": _pick_better_fixed_code(existing, item),
            "source": merge_finding_sources(existing.source, item.source),
            "evidence": existing.evidence or item.evidence,
            "confidence": confidence,
            "impact": existing.impact or item.impact,
            "tags": merged_tags,
        }
    )


def merge_duplicate_findings(findings: list[Finding]) -> tuple[list[Finding], int]:
    """Deterministically merge findings sharing category and close line numbers."""
    merged: list[Finding] = []
    merged_count = 0

    for item in findings:
        matched_idx: int | None = None
        for idx, existing in enumerate(merged):
            if existing.category != item.category:
                continue
            same_source = existing.source == item.source
            if existing.line_start is not None and item.line_start is not None:
                close_lines = abs(existing.line_start - item.line_start) <= 1
                if not close_lines:
                    continue
                if same_source and existing.title.lower() != item.title.lower():
                    continue
                matched_idx = idx
                break
            elif existing.title.lower() == item.title.lower():
                matched_idx = idx
                break

        if matched_idx is None:
            merged.append(item)
            continue

        merged_count += 1
        merged[matched_idx] = merge_two_findings(merged[matched_idx], item)

    return merged, merged_count
