from pathlib import Path

from app.tools.static_analysis import run_bandit, run_ruff

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"


def test_ruff_and_bandit_on_buggy_app() -> None:
    code = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")

    ruff_findings = run_ruff(code, filename="buggy_app.py")
    bandit_findings = run_bandit(code, filename="buggy_app.py")

    assert len(ruff_findings) >= 4
    assert all(f.source == "ruff" for f in ruff_findings)
    assert any(f.title.startswith("F401:") for f in ruff_findings)
    assert any(f.category in ("bug", "security") for f in ruff_findings)

    assert len(bandit_findings) >= 3
    assert all(f.source == "bandit" for f in bandit_findings)
    assert all(f.category == "security" for f in bandit_findings)
    assert any(f.severity in ("high", "medium") for f in bandit_findings)


def test_ruff_and_bandit_on_clean_app() -> None:
    code = (SAMPLES_DIR / "clean_app.py").read_text(encoding="utf-8")

    ruff_findings = run_ruff(code, filename="clean_app.py")
    bandit_findings = run_bandit(code, filename="clean_app.py")

    assert ruff_findings == []
    assert bandit_findings == []


def test_non_python_language_returns_empty() -> None:
    js_code = "const x = eval('2 + 2');\nconsole.log(x);\n"

    assert run_ruff(js_code, filename="app.js", language="javascript") == []
    assert run_bandit(js_code, filename="app.js", language="javascript") == []


def test_syntax_error_becomes_single_bug_finding() -> None:
    broken_code = "def ok():\n    return 1\n\ndef broken(:\n    pass\n"

    ruff_findings = run_ruff(broken_code, filename="broken.py")
    bandit_findings = run_bandit(broken_code, filename="broken.py")

    assert len(ruff_findings) == 1
    assert ruff_findings[0].category == "bug"
    assert ruff_findings[0].line_start == 4
    assert "SyntaxError" in ruff_findings[0].title

    assert len(bandit_findings) == 1
    assert bandit_findings[0].category == "bug"
    assert bandit_findings[0].line_start == 4
