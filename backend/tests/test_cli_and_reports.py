import json
from pathlib import Path

import pytest

from app.reports import to_markdown, to_sarif
from app.schemas import Finding, ReviewResult
from codereview.__main__ import main as cli_main


def test_reports_markdown_and_sarif_shape() -> None:
    result = ReviewResult(
        findings=[
            Finding(
                id="f1",
                category="security",
                severity="high",
                title="Unsafe eval()",
                description="Arbitrary code execution.",
                line_start=4,
                line_end=4,
                suggestion="Use literal_eval.",
                fixed_code="ast.literal_eval(expr)",
                source="llm",
            ),
            Finding(
                id="f2",
                category="style",
                severity="low",
                title="Unused import",
                description="Unused module.",
                line_start=1,
                line_end=1,
                suggestion="Remove import.",
                source="ruff",
            ),
        ],
        summary="2 issues found.",
        counts_by_severity={"high": 1, "low": 1},
        counts_by_category={"security": 1, "style": 1},
    )

    md = to_markdown(result, filename="app.py")
    assert "# Code Review Report — `app.py`" in md
    assert "[HIGH] Unsafe eval()" in md

    sarif = to_sarif(result, filename="app.py")
    assert sarif["version"] == "2.1.0"
    run = sarif["runs"][0]
    assert run["tool"]["driver"]["name"] == "CodeReview Agent"
    assert len(run["tool"]["driver"]["rules"]) == 2
    assert run["results"][0]["level"] == "error"
    assert run["results"][1]["level"] == "note"
    loc = run["results"][0]["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "app.py"
    assert loc["region"]["startLine"] == 4


def test_cli_formats_exit_codes_and_clean_stdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("MAX_CODE_CHARS", "500")

    target = tmp_path / "sample.py"
    target.write_text("x = eval('1 + 1')\n", encoding="utf-8")

    # JSON output, fail-on=none -> exit 0, stdout is valid JSON
    code = cli_main(["review", str(target), "--format", "json"])
    assert code == 0
    captured = capsys.readouterr()
    parsed_json = json.loads(captured.out)
    assert len(parsed_json["findings"]) >= 1
    assert "Reviewing sample.py" in captured.err

    # SARIF output with --fail-on high -> exit 1
    code_fail = cli_main(["review", str(target), "--format", "sarif", "--fail-on", "high"])
    assert code_fail == 1
    captured_sarif = capsys.readouterr()
    parsed_sarif = json.loads(captured_sarif.out)
    assert parsed_sarif["version"] == "2.1.0"

    # Markdown output to file
    out_md = tmp_path / "report.md"
    code_md = cli_main(["review", str(target), "--format", "md", "--output", str(out_md)])
    assert code_md == 0
    assert "# Code Review Report" in out_md.read_text(encoding="utf-8")

    # Missing file -> exit 2
    assert cli_main(["review", str(tmp_path / "missing.py")]) == 2

    # Oversize file -> exit 2
    big_file = tmp_path / "big.py"
    big_file.write_text("x = 1\n" * 200, encoding="utf-8")
    assert cli_main(["review", str(big_file)]) == 2
