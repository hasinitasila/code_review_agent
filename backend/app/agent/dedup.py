from app.schemas import Finding, FindingSource

SEVERITY_ORDER: dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "info": 4,
}
_SOURCE_ORDER: tuple[str, ...] = ("ruff", "bandit", "llm")


def merge_finding_sources(src_a: str, src_b: str) -> FindingSource:
    """Combine two finding source tags into canonical '+ '-joined order (e.g. 'ruff+llm')."""
    parts = set(src_a.split("+")) | set(src_b.split("+"))
    ordered = [src for src in _SOURCE_ORDER if src in parts]
    combined = "+".join(ordered) if ordered else "llm"
    return combined  # type: ignore[return-value]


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
        existing = merged[matched_idx]
        best_severity = (
            item.severity
            if SEVERITY_ORDER[item.severity] < SEVERITY_ORDER[existing.severity]
            else existing.severity
        )
        better_desc = (
            item.description
            if len(item.description) > len(existing.description)
            else existing.description
        )
        existing_has_static = any(
            s in existing.source.split("+") for s in ("ruff", "bandit")
        )
        better_title = (
            existing.title
            if existing_has_static
            else (item.title if len(item.title) > len(existing.title) else existing.title)
        )
        merged[matched_idx] = existing.model_copy(
            update={
                "severity": best_severity,
                "title": better_title,
                "description": better_desc,
                "suggestion": item.suggestion
                if len(item.suggestion) > len(existing.suggestion)
                else existing.suggestion,
                "fixed_code": existing.fixed_code or item.fixed_code,
                "source": merge_finding_sources(existing.source, item.source),
            }
        )

    return merged, merged_count
