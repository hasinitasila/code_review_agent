import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agent.orchestrator import run_review_sync
from app.config import Settings
from app.llm.mock_client import MockLLMClient
from app.main import app
from app.schemas import ReviewRequest
from app.tools.analyzers import get_analyzers_for
from app.tools.analyzers.bandit_analyzer import BanditAnalyzer
from app.tools.analyzers.eslint_analyzer import ESLintAnalyzer, parse_eslint_json
from app.tools.analyzers.ruff_analyzer import RuffAnalyzer
from app.tools.chunker import chunk_code
from app.tools.language import detect_language, resolve_language
from app.tools.registry import get_code_metrics
from app.tools.static_analysis import run_bandit, run_ruff

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"


def test_detect_language_extensions_and_heuristics() -> None:
    assert detect_language("app.py", "") == "python"
    assert detect_language("index.ts", "") == "typescript"
    assert detect_language("index.tsx", "") == "typescript"
    assert detect_language("main.mjs", "") == "javascript"
    assert detect_language(None, "#!/usr/bin/env python3\nx = 1\n") == "python"
    assert detect_language(None, "#!/usr/bin/env node\nconst x = 1\n") == "javascript"
    assert detect_language(None, "interface User {\n  id: string\n}\n") == "typescript"
    assert detect_language(None, "export function greet(name) {\n  return name\n}\n") == "javascript"
    assert detect_language("notes.txt", "hello world\n") == "other"

    assert resolve_language("app.ts", "", "auto") == "typescript"
    assert resolve_language("app.ts", "", "javascript") == "javascript"


def test_analyzer_registry_and_ruff_bandit_parity() -> None:
    py_names = [a.name for a in get_analyzers_for("python", Settings(semgrep_enabled=False))]
    assert py_names == ["ruff", "bandit"]

    js_names = [a.name for a in get_analyzers_for("javascript", Settings(semgrep_enabled=False))]
    assert js_names == ["eslint"]

    ts_names = [a.name for a in get_analyzers_for("typescript", Settings(semgrep_enabled=True))]
    assert ts_names == ["eslint", "semgrep"]

    assert get_analyzers_for("other", Settings(semgrep_enabled=True)) == []

    buggy_py = (SAMPLES_DIR / "buggy_app.py").read_text(encoding="utf-8")
    assert RuffAnalyzer().run(buggy_py, "buggy_app.py") == run_ruff(
        buggy_py, filename="buggy_app.py", language="python"
    )
    assert BanditAnalyzer().run(buggy_py, "buggy_app.py") == run_bandit(
        buggy_py, filename="buggy_app.py", language="python"
    )


def test_parse_eslint_json_and_missing_node_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    sample_output = json.dumps(
        [
            {
                "filePath": "target.js",
                "messages": [
                    {
                        "ruleId": "security/detect-eval-with-expression",
                        "severity": 2,
                        "message": "eval with argument of type Identifier",
                        "line": 2,
                        "endLine": 2,
                    },
                    {
                        "ruleId": "eqeqeq",
                        "severity": 1,
                        "message": "Expected '===' and instead saw '=='",
                        "line": 50,
                        "endLine": 50,
                    },
                    {
                        "ruleId": "semi",
                        "severity": 1,
                        "message": "Missing semicolon",
                        "line": 3,
                    },
                ],
            }
        ]
    )

    findings = parse_eslint_json(sample_output, line_count=10)
    assert len(findings) == 3
    assert findings[0].category == "security"
    assert findings[0].severity == "high"
    assert findings[0].source == "eslint"
    assert findings[1].category == "bug"
    assert findings[1].line_start == 10  # clamped to line_count
    assert findings[2].category == "style"

    monkeypatch.setattr("app.tools.analyzers.eslint_analyzer.shutil.which", lambda _: None)
    analyzer = ESLintAnalyzer()
    assert analyzer.is_available() is False
    res = analyzer.run("const x = eval(y);\n", filename="a.js")
    assert res == []
    assert analyzer.last_warnings
    assert "npm install in backend/tools/eslint" in analyzer.last_warnings[0]


def test_js_chunking_and_metrics() -> None:
    js_code = (
        "function first(a) {\n"
        "  if (a) {\n"
        "    return '{not a brace}'; // }\n"
        "  }\n"
        "  return 0;\n"
        "}\n\n"
        "const second = (items) => {\n"
        "  for (const x of items) {\n"
        "    console.log(x);\n"
        "  }\n"
        "}\n"
    )
    metrics = get_code_metrics(js_code, language="javascript")
    assert metrics["function_count"] == 2
    assert metrics["max_nesting_depth"] >= 2
    assert metrics["syntax_valid"] is True

    # Force multi-chunk splitting on JS
    chunks = chunk_code(js_code, language="javascript", max_chars=80)
    assert len(chunks) >= 2
    assert any("function:first" in c["label"] for c in chunks)


def test_mock_js_review_and_new_samples_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.tools.analyzers.eslint_analyzer.shutil.which", lambda _: None)
    js_code = (SAMPLES_DIR / "buggy_js.js").read_text(encoding="utf-8")

    result = run_review_sync(
        ReviewRequest(code=js_code, filename="buggy_js.js", language="auto", mode="code"),
        llm_client=MockLLMClient(delay_seconds=0.0),
        settings=Settings(llm_provider="mock", llm_max_retries=0),
    )
    titles = " ".join(f.title.lower() for f in result.findings)
    assert "eval" in titles
    assert "innerhtml" in titles or "xss" in titles

    client = TestClient(app)
    list_res = client.get("/samples")
    assert list_res.status_code == 200
    ids = {item["id"] for item in list_res.json()}
    assert {"buggy_js", "buggy_ts", "sample_diff_bug"}.issubset(ids)

    for sample_id in ("buggy_js", "buggy_ts", "sample_diff_bug"):
        detail_res = client.get(f"/samples/{sample_id}")
        assert detail_res.status_code == 200
        assert detail_res.json()["content"]
