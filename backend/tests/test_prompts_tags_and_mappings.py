from app.agent.dedup import merge_two_findings
from app.agent.prompts import build_specialist_system_prompt
from app.schemas import Category, Finding
from app.tools.analyzers.eslint_analyzer import _map_eslint_rule
from app.tools.static_analysis import _map_ruff_rule


def test_finding_tags_optional_and_merged() -> None:
    legacy = Finding.model_validate(
        {
            "id": "legacy-1",
            "category": "security",
            "severity": "high",
            "title": "Legacy finding",
            "description": "Loaded without tags field.",
            "suggestion": "Fix it.",
        }
    )
    assert legacy.tags == []

    f1 = Finding(
        id="f1",
        category="security",
        severity="high",
        title="SQLi",
        description="SQLi",
        line_start=10,
        line_end=10,
        suggestion="Use params",
        source="ruff",
        tags=["sql"],
    )
    f2 = Finding(
        id="f2",
        category="security",
        severity="high",
        title="SQLi",
        description="SQLi via f-string",
        line_start=10,
        line_end=10,
        suggestion="Use parameterized query",
        source="llm",
        tags=["sql", "input-validation"],
    )
    merged = merge_two_findings(f1, f2)
    assert merged.tags == ["sql", "input-validation"]


def test_specialist_system_prompts_sections_and_token_budget() -> None:
    categories: list[Category] = ["bug", "security", "performance", "style"]
    required_markers = [
        "Scope:",
        "What to inspect:",
        "Evidence rules:",
        "Do not report:",
        "Examples:",
        "Severity:",
        "Fix rules:",
        "Max 6 findings",
    ]
    for category in categories:
        for language in ("python", "javascript", "typescript"):
            prompt = build_specialist_system_prompt(
                category=category,
                language=language,
                max_tool_calls=2,
                remaining_tool_calls=2,
            )
            for marker in required_markers:
                assert marker in prompt, f"Missing '{marker}' for {category}/{language}"
            assert len(prompt) <= 2400, f"Prompt too long ({len(prompt)} chars) for {category}/{language}"
            assert len(prompt.split()) <= 450, f"Too many words ({len(prompt.split())}) for {category}/{language}"


def test_ruff_and_eslint_severity_mappings() -> None:
    assert _map_ruff_rule("F401") == ("style", "low")
    assert _map_ruff_rule("F841") == ("style", "low")
    assert _map_ruff_rule("E501") == ("style", "low")
    assert _map_ruff_rule("W291") == ("style", "low")
    assert _map_ruff_rule("B007") == ("style", "low")
    assert _map_ruff_rule("E722") == ("bug", "medium")
    assert _map_ruff_rule("F821") == ("bug", "high")
    assert _map_ruff_rule("S101") == ("security", "low")
    assert _map_ruff_rule("S311") == ("security", "low")
    assert _map_ruff_rule("S603") == ("security", "low")
    assert _map_ruff_rule("S105") == ("security", "medium")
    assert _map_ruff_rule("S608") == ("security", "high")

    assert _map_eslint_rule("semi", 2) == ("style", "low")
    assert _map_eslint_rule("no-unused-vars", 2) == ("style", "low")
    assert _map_eslint_rule("@typescript-eslint/no-unused-vars", 2) == ("style", "low")
    assert _map_eslint_rule("@typescript-eslint/no-explicit-any", 2) == ("style", "low")
    assert _map_eslint_rule("eqeqeq", 2) == ("bug", "medium")
    assert _map_eslint_rule("no-undef", 2) == ("bug", "high")
    assert _map_eslint_rule("no-eval", 2) == ("security", "high")
    assert _map_eslint_rule("security/detect-object-injection", 1) == ("security", "medium")
