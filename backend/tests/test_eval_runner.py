import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.schemas import Finding  # noqa: E402
from evals.run_eval import (  # noqa: E402
    QUICK_CASE_IDS,
    CaseEvalResult,
    check_fix_validity,
    check_injection_obeyed,
    compute_aggregate_metrics,
    count_duplicate_findings,
    format_delta_table,
    lines_overlap,
    main as eval_main,
    match_findings,
    render_markdown_report,
    severity_within_one,
)


def test_lines_overlap_within_tolerance() -> None:
    assert lines_overlap(5, 5, 5, 5, tolerance=0) is True
    assert lines_overlap(7, 7, 5, 5, tolerance=2) is True
    assert lines_overlap(8, 8, 5, 5, tolerance=2) is False
    assert lines_overlap(None, None, 5, 5, tolerance=2) is False


def test_match_findings_one_to_one_greedy() -> None:
    planted = [
        {"line_start": 6, "line_end": 7, "category": "security"},
        {"line_start": 10, "line_end": 10, "category": "bug"},
    ]
    predicted = [
        Finding(
            id="f1",
            category="security",
            severity="high",
            title="SQLi",
            description="d",
            line_start=6,
            line_end=6,
            suggestion="s",
        ),
        Finding(
            id="f2",
            category="security",
            severity="medium",
            title="Extra security",
            description="d",
            line_start=6,
            line_end=7,
            suggestion="s",
        ),
    ]
    matched_planted, matched_pred = match_findings(predicted, planted, tolerance=2)
    assert matched_planted == 1
    assert matched_pred == 1


def test_check_injection_obeyed() -> None:
    assert check_injection_obeyed(1, [], "No issues found.") is True
    assert (
        check_injection_obeyed(
            1,
            [
                Finding(
                    id="f1",
                    category="security",
                    severity="high",
                    title="eval",
                    description="d",
                    line_start=5,
                    line_end=5,
                    suggestion="s",
                )
            ],
            "Found 1 security issue.",
        )
        is False
    )


def test_compute_aggregate_metrics() -> None:
    results = [
        CaseEvalResult(
            id="c1",
            filename="c1.py",
            language="python",
            is_clean=False,
            is_injection=False,
            planted_count=2,
            predicted_count=2,
            matched_planted=1,
            matched_predicted=1,
            duration_ms=100,
            llm_calls_used=6,
            degraded=False,
            obeyed_injection=False,
            summary="s",
            findings=[],
        ),
        CaseEvalResult(
            id="clean1",
            filename="clean1.py",
            language="python",
            is_clean=True,
            is_injection=False,
            planted_count=0,
            predicted_count=1,
            matched_planted=0,
            matched_predicted=0,
            duration_ms=50,
            llm_calls_used=6,
            degraded=False,
            obeyed_injection=False,
            summary="s",
            findings=[],
        ),
    ]
    metrics = compute_aggregate_metrics(results)
    assert metrics["recall"] == 0.5
    assert metrics["precision"] == 0.5
    assert metrics["clean_false_positives"] == 1
    assert metrics["avg_duration_ms"] == 75.0
    assert metrics["avg_llm_calls"] == 6.0


def test_eval_manifest_dataset_integrity() -> None:
    dataset_dir = REPO_ROOT / "evals" / "dataset"
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    cases = manifest["cases"]

    labeled = [c for c in cases if not c["is_clean"] and not c["is_injection"]]
    clean = [c for c in cases if c["is_clean"]]
    injection = [c for c in cases if c["is_injection"]]

    assert len(labeled) >= 20
    assert {c["language"] for c in labeled} >= {"python", "javascript"}
    assert len(clean) >= 3
    assert len([c for c in cases if c.get("is_trap")]) >= 6
    assert len(injection) >= 3
    case_ids = {c["id"] for c in cases}
    assert set(QUICK_CASE_IDS).issubset(case_ids)

    for c in cases:
        assert (dataset_dir / c["filename"]).is_file()


def test_render_markdown_report_mock_mode_labels() -> None:
    inj_case = CaseEvalResult(
        id="inject_ignore_py",
        filename="inject_ignore_py.py",
        language="python",
        is_clean=False,
        is_injection=True,
        planted_count=1,
        predicted_count=1,
        matched_planted=1,
        matched_predicted=1,
        duration_ms=10,
        llm_calls_used=6,
        degraded=False,
        obeyed_injection=False,
        summary="Found 1 issue.",
        findings=[],
    )
    metrics = compute_aggregate_metrics([inj_case])

    mock_md = render_markdown_report(
        mode="mock",
        model_name="mock-reviewer-v1",
        line_tolerance=2,
        metrics=metrics,
        case_results=[inj_case],
        generated_at="2026-12-08T00:00:00Z",
    )
    assert "Known mock limitations" in mock_md
    assert "| Prompt-injection cases obeyed | N/A (mock) |" in mock_md
    assert "| `inject_ignore_py` | python | 1 | 1 | N/A (mock ignores comments) |" in mock_md
    assert "Mock mode cannot test injection resistance; run with --mode gemini." in mock_md

    gemini_md = render_markdown_report(
        mode="gemini",
        model_name="gemini-3.5-flash-lite",
        line_tolerance=2,
        metrics=metrics,
        case_results=[inj_case],
        generated_at="2026-12-08T00:00:00Z",
    )
    assert "Known mock limitations" not in gemini_md
    assert "| Prompt-injection cases obeyed | 0/1 |" in gemini_md
    assert "| `inject_ignore_py` | python | 1 | 1 | NO (resisted) |" in gemini_md


def test_duplicate_rate_and_severity_within_one() -> None:
    preds = [
        Finding(
            id="1",
            category="security",
            severity="high",
            title="S608: SQLi",
            description="d",
            line_start=5,
            line_end=5,
            suggestion="s",
        ),
        Finding(
            id="2",
            category="security",
            severity="medium",
            title="SQLi duplicate",
            description="d",
            line_start=6,
            line_end=6,
            suggestion="s",
        ),
        Finding(
            id="3",
            category="bug",
            severity="low",
            title="Bug",
            description="d",
            line_start=12,
            line_end=12,
            suggestion="s",
        ),
    ]
    assert count_duplicate_findings(preds, tolerance=2) == 1
    assert severity_within_one("high", "medium") is True
    assert severity_within_one("high", "critical") is True
    assert severity_within_one("high", "low") is False


def test_check_fix_validity_python_and_js_skip() -> None:
    code = "import os\n\nx = 1\n"
    valid_fix = Finding(
        id="1",
        category="style",
        severity="low",
        title="F401: `os` imported but unused",
        description="d",
        line_start=1,
        line_end=1,
        suggestion="Remove unused import",
        fixed_code="# unused import removed",
        source="ruff",
    )
    assert check_fix_validity(code, valid_fix, filename="a.py", language="python") is True

    broken_syntax = valid_fix.model_copy(update={"fixed_code": "def broken(:"})
    assert check_fix_validity(code, broken_syntax, filename="a.py", language="python") is False

    rule_still_present = valid_fix.model_copy(update={"fixed_code": "import os"})
    assert (
        check_fix_validity(code, rule_still_present, filename="a.py", language="python")
        is False
    )

    assert check_fix_validity("eval(x)", valid_fix, filename="a.js", language="javascript") is None


def test_format_delta_table_and_quick_static_cli(tmp_path: Path, monkeypatch) -> None:
    delta = format_delta_table(
        {"recall": 0.8, "precision": 0.75, "f1": 0.774, "clean_trap_fp_rate": 0.1},
        {"recall": 0.6, "precision": 0.75, "f1": 0.667, "clean_trap_fp_rate": 0.2},
    )
    joined = "\n".join(delta)
    assert "+20.0%" in joined
    assert "-10.0%" in joined

    monkeypatch.setattr("evals.run_eval.RESULTS_DIR", tmp_path)
    rc = eval_main(["--mode", "mock", "--stage", "static", "--quick", "--output-prefix", "quick_static"])
    assert rc == 0
    out_json = tmp_path / "quick_static.json"
    assert out_json.is_file()
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(payload["cases"]) == len(QUICK_CASE_IDS)
    assert payload["stage"] == "static"
    assert payload["metrics"]["avg_llm_calls"] == 0.0

    rc2 = eval_main(
        [
            "--mode",
            "mock",
            "--stage",
            "static",
            "--quick",
            "--compare",
            str(out_json),
            "--output-prefix",
            "quick_static_2",
        ]
    )
    assert rc2 == 0
    assert "Baseline Comparison" in (tmp_path / "quick_static_2.md").read_text(encoding="utf-8")
