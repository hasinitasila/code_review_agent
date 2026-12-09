import json
import sqlite3
from pathlib import Path
import uuid

from app.agent.evidence import verify_evidence
from app.agent.orchestrator import run_review_with_trace
from app.agent.prompts import VerifierDecisionItem
from app.agent.verifier import (
    apply_confidence_gating,
    apply_verifier_decisions,
    validate_python_fixes,
)
from app.config import Settings
from app.llm.base import LLMClient, LLMResponseError
from app.llm.mock_client import MockLLMClient
from app.reports import to_markdown, to_patch, to_sarif
from app.schemas import Finding, ReviewRequest, ReviewResult
from app.storage import get_review


def test_evidence_found_relocated_and_dropped() -> None:
    code = (
        "def alpha():\n"
        "    return 1\n"
        "\n"
        "def beta(x):\n"
        "    return eval(x)\n"
        "\n"
        "def gamma():\n"
        "    return 3\n"
    )
    f_found = Finding(
        id="llm-1",
        category="security",
        severity="high",
        title="eval",
        description="d",
        line_start=4,
        line_end=5,
        suggestion="s",
        source="llm",
        evidence="return   eval(x)",
        confidence="high",
    )
    f_relocate = Finding(
        id="llm-2",
        category="bug",
        severity="medium",
        title="gamma",
        description="d",
        line_start=1,
        line_end=1,
        suggestion="s",
        source="llm",
        evidence="return 3",
        confidence="medium",
    )
    f_missing = Finding(
        id="llm-3",
        category="bug",
        severity="medium",
        title="ghost",
        description="d",
        line_start=2,
        line_end=2,
        suggestion="s",
        source="llm",
        evidence="nonexistent_call(42)",
        confidence="high",
    )
    f_static = Finding(
        id="ruff-1",
        category="style",
        severity="low",
        title="F401",
        description="d",
        line_start=1,
        line_end=1,
        suggestion="s",
        source="ruff",
    )

    kept, verified_ids, reasons, dropped_cnt = verify_evidence(
        [f_found, f_relocate, f_missing, f_static], code
    )

    assert dropped_cnt == 1
    assert reasons == ["llm-3: evidence not found"]
    assert [f.id for f in kept] == ["llm-1", "llm-2", "ruff-1"]
    assert verified_ids == {"llm-1", "llm-2", "ruff-1"}
    relocated = next(f for f in kept if f.id == "llm-2")
    assert relocated.line_start == 8


def test_verifier_decisions_apply_keep_reject_merge_and_static_reason_guard() -> None:
    static_f = Finding(
        id="s1",
        category="security",
        severity="high",
        title="S608: SQLi",
        description="Ruff rule S608: generic",
        line_start=3,
        line_end=3,
        suggestion="Address S608",
        source="ruff",
    )
    llm_dup = Finding(
        id="l1",
        category="security",
        severity="high",
        title="SQL injection in query",
        description="User input `name` is interpolated into `query`.",
        line_start=3,
        line_end=3,
        suggestion="Use parameterized query.",
        fixed_code='cur.execute("SELECT * FROM users WHERE name = ?", (name,))',
        source="llm",
        evidence="cur.execute(query)",
        confidence="high",
    )
    llm_fp = Finding(
        id="l2",
        category="bug",
        severity="medium",
        title="False positive",
        description="d",
        line_start=5,
        line_end=5,
        suggestion="s",
        source="llm",
        evidence="x = 1",
        confidence="medium",
    )

    decisions = [
        VerifierDecisionItem(id="s1", decision="reject", reason=""),  # empty reason cannot reject static
        VerifierDecisionItem(id="l1", decision="merge_into", merge_target="s1", verdict="confirmed", reason="Duplicate"),
        VerifierDecisionItem(id="l2", decision="reject", reason="Safe assignment"),
    ]
    kept, kept_ids, merged_cnt, dropped_cnt, reasons = apply_verifier_decisions(
        [static_f, llm_dup, llm_fp], decisions
    )

    assert merged_cnt == 1
    assert dropped_cnt == 1
    assert reasons == ["l2: Safe assignment"]
    assert len(kept) == 1
    assert kept[0].source == "ruff+llm"
    assert kept[0].title == "S608: SQLi"
    assert "name" in kept[0].description
    assert "s1" in kept_ids

    # Static finding WITH reason IS rejected
    kept2, _, _, dropped2, reasons2 = apply_verifier_decisions(
        [static_f],
        [VerifierDecisionItem(id="s1", decision="reject", reason="Whitelisted table name")],
    )
    assert kept2 == []
    assert dropped2 == 1
    assert reasons2 == ["s1: Whitelisted table name"]


def test_confidence_gating_and_uncertain_separation() -> None:
    c_confirmed = Finding(
        id="f1",
        category="security",
        severity="high",
        title="Confirmed SQLi",
        description="d",
        line_start=2,
        line_end=2,
        suggestion="s",
        source="llm",
        confidence="high",
        verdict="confirmed",
    )
    c_downgrade = Finding(
        id="f2",
        category="bug",
        severity="high",
        title="Likely bug",
        description="d",
        line_start=4,
        line_end=4,
        suggestion="s",
        source="llm",
        confidence="medium",
        verdict="likely",
    )
    c_low_conf = Finding(
        id="f3",
        category="security",
        severity="critical",
        title="Low conf critical",
        description="d",
        line_start=6,
        line_end=6,
        suggestion="s",
        source="llm",
        confidence="low",
        verdict="confirmed",
    )

    main, uncertain = apply_confidence_gating(
        [c_confirmed, c_downgrade, c_low_conf],
        evidence_verified_ids={"f1", "f2", "f3"},
        verifier_kept_ids={"f1", "f2", "f3"},
    )

    assert [f.id for f in main] == ["f1", "f2"]
    assert main[0].severity == "high"
    assert main[1].severity == "medium"
    assert [f.id for f in uncertain] == ["f3"]
    assert uncertain[0].verdict == "uncertain"

    res = ReviewResult(
        findings=main,
        uncertain_findings=uncertain,
        summary="Done",
        counts_by_severity={"high": 1, "medium": 1},
        counts_by_category={"security": 1, "bug": 1},
    )
    md = to_markdown(res, filename="a.py")
    sarif = to_sarif(res, filename="a.py")
    assert "Uncertain Findings (Appendix)" in md
    assert "Low conf critical" in md
    assert len(sarif["runs"][0]["results"]) == 2
    assert all("Low conf critical" not in r["message"]["text"] for r in sarif["runs"][0]["results"])


def test_malformed_verifier_output_falls_back_to_deterministic_path() -> None:
    class _MalformedVerifierLLM(LLMClient):
        provider_name = "mock"
        model_name = "malformed-verifier-stub"

        def __init__(self) -> None:
            self._delegate = MockLLMClient(delay_seconds=0.0)

        def generate_text(self, system: str, prompt: str) -> str:
            return self._delegate.generate_text(system, prompt)

        def generate_json(self, system: str, prompt: str, schema):
            if "Review Verifier agent" in system:
                raise LLMResponseError("Malformed VerifierOutput JSON")
            return self._delegate.generate_json(system, prompt, schema)

    code = "def f(x):\n    return eval(x)\n"
    result, trace = run_review_with_trace(
        ReviewRequest(code=code, filename="app.py", language="python"),
        llm_client=_MalformedVerifierLLM(),
        settings=Settings(llm_provider="mock", llm_max_retries=0),
    )

    assert result.degraded is True
    assert "verifier" in result.failed_agents
    assert any(f.category == "security" for f in result.findings)
    assert any(e.type == "warning" and "verifier" in e.agent for e in trace)


def test_old_saved_review_fixture_loads_cleanly(tmp_path: Path) -> None:
    legacy_payload = {
        "findings": [
            {
                "id": "finding-001",
                "category": "security",
                "severity": "high",
                "title": "eval()",
                "description": "Unsafe eval",
                "line_start": 2,
                "line_end": 2,
                "suggestion": "Use literal_eval",
                "fixed_code": None,
                "source": "llm",
            }
        ],
        "summary": "Legacy review",
        "counts_by_severity": {"high": 1},
        "counts_by_category": {"security": 1},
        "llm_calls_used": 6,
        "tools_called": ["run_ruff"],
        "duration_ms": 100,
        "warnings": [],
        "degraded": False,
        "failed_agents": [],
    }
    loaded = ReviewResult.model_validate(legacy_payload)
    assert loaded.uncertain_findings == []
    assert loaded.findings[0].evidence is None
    assert loaded.findings[0].fix_validated is None

    db_file = tmp_path / "legacy_review.db"
    review_id = str(uuid.uuid4())
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_version (version) VALUES (1)")
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT INTO settings (key, value) VALUES ('store_code', 'true')")
    conn.execute(
        """
        CREATE TABLE reviews (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, filename TEXT NOT NULL,
            language TEXT NOT NULL, mode TEXT NOT NULL, code_hash TEXT NOT NULL,
            code TEXT, stored_code INTEGER NOT NULL DEFAULT 1,
            result_json TEXT NOT NULL, trace_json TEXT,
            degraded INTEGER NOT NULL DEFAULT 0, duration_ms INTEGER NOT NULL DEFAULT 0,
            model TEXT NOT NULL, provider TEXT NOT NULL, finding_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            review_id,
            "2026-01-01T00:00:00+00:00",
            "legacy.py",
            "python",
            "code",
            "hash",
            "x = 1",
            1,
            json.dumps(legacy_payload),
            "[]",
            0,
            100,
            "mock-reviewer-v1",
            "mock",
            1,
        ),
    )
    conn.commit()
    conn.close()

    detail = get_review(review_id, db_path=db_file)
    assert detail is not None
    assert detail.result.uncertain_findings == []
    assert detail.result.findings[0].verdict is None


def test_python_fix_validation_and_patch_exclusion() -> None:
    code = "def f(x):\n    return eval(x)\n"
    valid = Finding(
        id="f1",
        category="security",
        severity="high",
        title="eval",
        description="d",
        line_start=2,
        line_end=2,
        suggestion="s",
        fixed_code="    return int(x)",
        source="llm",
    )
    invalid = Finding(
        id="f2",
        category="bug",
        severity="medium",
        title="broken fix",
        description="d",
        line_start=2,
        line_end=2,
        suggestion="s",
        fixed_code="    return (((",
        source="llm",
    )

    validated = validate_python_fixes([valid, invalid], code=code, language="python")
    assert validated[0].fix_validated is True
    assert validated[1].fix_validated is False

    patch = to_patch(
        ReviewResult(findings=validated, summary="ok"),
        filename="f.py",
        original_code=code,
    )
    assert "return int(x)" in patch
    assert "return (((" not in patch
