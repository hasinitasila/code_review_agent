"""Pure report formatters (Markdown and SARIF 2.1.0) for ReviewResult."""

from __future__ import annotations

from typing import Any

from app.schemas import ReviewResult, Severity

SARIF_SCHEMA = (
    "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/"
    "Schemata/sarif-schema-2.1.0.json"
)

_SARIF_LEVEL_MAP: dict[Severity, str] = {
    "critical": "error",
    "high": "error",
    "medium": "warning",
    "low": "note",
    "info": "note",
}


def to_markdown(result: ReviewResult, filename: str = "snippet.py") -> str:
    """Format a ReviewResult as a readable Markdown report."""
    lines: list[str] = [f"# Code Review Report — `{filename}`", ""]

    if result.degraded:
        failed = ", ".join(result.failed_agents) if result.failed_agents else "unknown"
        lines.extend(
            [
                f"> **Partial review (degraded):** The following agent(s) did not complete: `{failed}`.",
                "",
            ]
        )

    if result.summary:
        lines.extend(["## Summary", "", result.summary, ""])

    lines.extend(
        [
            "## Counts",
            "",
            f"- **Total findings:** {len(result.findings)}",
            f"- **By severity:** {result.counts_by_severity}",
            f"- **By category:** {result.counts_by_category}",
            "",
            "## Findings",
            "",
        ]
    )

    if not result.findings and not result.uncertain_findings:
        lines.append("No issues found.")
        return "\n".join(lines) + "\n"

    if not result.findings:
        lines.extend(["No confirmed or likely issues found.", ""])
    else:
        for item in result.findings:
            lines.extend(_format_markdown_finding(item))

    if result.uncertain_findings:
        lines.extend(["## Uncertain Findings (Appendix)", ""])
        for item in result.uncertain_findings:
            lines.extend(_format_markdown_finding(item))

    return "\n".join(lines)


def _format_markdown_finding(item: Any) -> list[str]:
    if item.line_start:
        loc = (
            f"Lines {item.line_start}-{item.line_end}"
            if item.line_end and item.line_end != item.line_start
            else f"Line {item.line_start}"
        )
    else:
        loc = "File-level"

    out = [
        f"### [{item.severity.upper()}] {item.title}",
        "",
        f"- **Category:** {item.category} · **Location:** {loc} · **Source:** {item.source}",
        "",
        item.description,
        "",
        f"**Suggestion:** {item.suggestion}",
        "",
    ]
    if item.fixed_code:
        out.extend(["```", item.fixed_code, "```", ""])
    return out


def to_patch(result: ReviewResult, filename: str = "snippet.py", original_code: str = "") -> str:
    """Export validated fixes as a unified-style patch, excluding fix_validated=False."""
    lines = original_code.splitlines() if original_code else []
    hunks: list[str] = []
    for item in result.findings:
        if not item.fixed_code or item.fix_validated is False or item.line_start is None:
            continue
        start = max(1, item.line_start)
        end = max(start, item.line_end or start)
        old_slice = lines[start - 1 : end] if lines else []
        new_slice = item.fixed_code.splitlines()
        hunk_lines = [f"@@ -{start},{len(old_slice)} +{start},{len(new_slice)} @@"]
        hunk_lines.extend(f"-{line}" for line in old_slice)
        hunk_lines.extend(f"+{line}" for line in new_slice)
        hunks.append("\n".join(hunk_lines))
    if not hunks:
        return ""
    return "\n".join([f"--- a/{filename}", f"+++ b/{filename}", *hunks]) + "\n"


def to_sarif(result: ReviewResult, filename: str = "snippet.py") -> dict[str, Any]:
    """Format a ReviewResult as a SARIF 2.1.0 dictionary."""
    rules_by_id: dict[str, dict[str, Any]] = {}
    sarif_results: list[dict[str, Any]] = []

    for item in result.findings:
        rule_id = f"{item.category}/{item.id}"
        if rule_id not in rules_by_id:
            rules_by_id[rule_id] = {
                "id": rule_id,
                "name": item.category,
                "shortDescription": {"text": item.title},
                "fullDescription": {"text": item.description},
                "properties": {"category": item.category, "source": item.source},
            }

        region: dict[str, int] = {}
        if item.line_start is not None and item.line_start >= 1:
            region["startLine"] = item.line_start
            if item.line_end is not None and item.line_end >= item.line_start:
                region["endLine"] = item.line_end

        physical_location: dict[str, Any] = {
            "artifactLocation": {"uri": filename},
        }
        if region:
            physical_location["region"] = region

        sarif_results.append(
            {
                "ruleId": rule_id,
                "level": _SARIF_LEVEL_MAP.get(item.severity, "note"),
                "message": {"text": f"{item.title} — {item.suggestion}"},
                "locations": [{"physicalLocation": physical_location}],
            }
        )

    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "CodeReview Agent",
                        "rules": list(rules_by_id.values()),
                    }
                },
                "results": sarif_results,
            }
        ],
    }


def combine_results(file_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate counts_by_severity, counts_by_category, and totals across batch files."""
    counts_by_severity: dict[str, int] = {}
    counts_by_category: dict[str, int] = {}
    total_findings = 0
    total_llm_calls = 0
    degraded_files: list[str] = []

    for entry in file_results:
        path = str(entry.get("path") or "unknown")
        res = entry.get("result")
        res_dict = res.model_dump() if isinstance(res, ReviewResult) else dict(res or {})
        findings = res_dict.get("findings") or []
        total_findings += len(findings)
        total_llm_calls += int(res_dict.get("llm_calls_used") or 0)
        if res_dict.get("degraded"):
            degraded_files.append(path)
        for sev, count in (res_dict.get("counts_by_severity") or {}).items():
            counts_by_severity[sev] = counts_by_severity.get(sev, 0) + int(count)
        for cat, count in (res_dict.get("counts_by_category") or {}).items():
            counts_by_category[cat] = counts_by_category.get(cat, 0) + int(count)

    return {
        "file_count": len(file_results),
        "total_findings": total_findings,
        "counts_by_severity": counts_by_severity,
        "counts_by_category": counts_by_category,
        "total_llm_calls_used": total_llm_calls,
        "degraded_files": degraded_files,
    }


def to_markdown_batch(file_results: list[dict[str, Any]]) -> str:
    """Format a combined Markdown report across multiple reviewed files."""
    agg = combine_results(file_results)
    lines: list[str] = [
        "# CodeReview Agent — Batch Review Report",
        "",
        f"- **Files reviewed:** {agg['file_count']}",
        f"- **Total findings:** {agg['total_findings']}",
        f"- **By severity:** {agg['counts_by_severity']}",
        f"- **By category:** {agg['counts_by_category']}",
        f"- **LLM calls used:** {agg['total_llm_calls_used']}",
        "",
    ]
    if agg["degraded_files"]:
        lines.append(f"- **Degraded files:** {', '.join(agg['degraded_files'])}")
        lines.append("")

    for entry in file_results:
        path = str(entry.get("path") or "unknown")
        res = entry.get("result")
        res_obj = res if isinstance(res, ReviewResult) else ReviewResult.model_validate(res)
        lines.append(to_markdown(res_obj, filename=path))
        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def to_sarif_batch(file_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Format a combined SARIF 2.1.0 report with one run and per-file artifact URIs."""
    rules_by_id: dict[str, dict[str, Any]] = {}
    all_results: list[dict[str, Any]] = []

    for entry in file_results:
        path = str(entry.get("path") or "unknown")
        res = entry.get("result")
        res_obj = res if isinstance(res, ReviewResult) else ReviewResult.model_validate(res)
        single = to_sarif(res_obj, filename=path)
        run = single["runs"][0]
        for rule in run["tool"]["driver"]["rules"]:
            if rule["id"] not in rules_by_id:
                rules_by_id[rule["id"]] = rule
        all_results.extend(run["results"])

    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "CodeReview Agent",
                        "rules": list(rules_by_id.values()),
                    }
                },
                "results": all_results,
            }
        ],
    }
