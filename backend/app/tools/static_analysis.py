import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from app.schemas import Category, Finding, FindingSource, Severity

CACHE_TMP_DIR = Path(__file__).resolve().parents[3] / ".cache" / "tmp"
TOOL_TIMEOUT_SECONDS = 20
RUFF_RULES = "E,W,F,B,S,PERF"

_PYTHON_EXTENSIONS = {".py", ".pyi", ""}
_STYLE_F_RULES = {"F401", "F841", "F541"}
_HIGH_SEVERITY_F_RULES = {"F821", "F823", "F831"}
_LOW_SEVERITY_S_RULES = {"S101", "S311", "S404", "S603", "S607"}
_MEDIUM_SEVERITY_S_RULES = {"S105", "S106", "S107", "S108", "S110", "S112"}


def is_python_target(filename: str | None, language: str | None) -> bool:
    """Return True when the input should be analyzed as Python source code."""
    if language is not None and language.strip():
        return language.strip().lower() in {"python", "py"}
    if filename:
        return Path(filename).suffix.lower() in _PYTHON_EXTENSIONS
    return True


def _syntax_error_finding(exc: SyntaxError, source: FindingSource) -> Finding:
    line_no = exc.lineno or 1
    detail = exc.msg or "invalid syntax"
    return Finding(
        id=f"{source}-syntax-{line_no}",
        category="bug",
        severity="high",
        title=f"SyntaxError: {detail}",
        description=f"Python parser failed near line {line_no}: {detail}.",
        line_start=line_no,
        line_end=line_no,
        suggestion="Fix the Python syntax error so static analysis and runtime parsing succeed.",
        source=source,
    )


def _tool_failure_finding(source: FindingSource, title: str, detail: str) -> Finding:
    return Finding(
        id=f"{source}-tool-error",
        category="bug",
        severity="info",
        title=title,
        description=detail,
        line_start=None,
        line_end=None,
        suggestion=f"Check the {source} tool installation or inspect the submitted snippet manually.",
        source=source,
    )


def _safe_temp_filename(filename: str) -> str:
    candidate = Path(filename or "snippet.py").name
    if not candidate.endswith(".py"):
        candidate = f"{Path(candidate).stem or 'snippet'}.py"
    return candidate


def _map_ruff_rule(code: str) -> tuple[Category, Severity]:
    upper = (code or "").upper()
    if upper.startswith("S"):
        if upper in _LOW_SEVERITY_S_RULES:
            return "security", "low"
        severity: Severity = "medium" if upper in _MEDIUM_SEVERITY_S_RULES else "high"
        return "security", severity
    if upper.startswith("PERF"):
        return "performance", "medium"
    if upper == "B007":
        return "style", "low"
    if upper.startswith("B"):
        return "bug", "medium"
    if upper == "E722":
        return "bug", "medium"
    if upper.startswith("F"):
        if upper in _STYLE_F_RULES:
            return "style", "low"
        sev: Severity = "high" if upper in _HIGH_SEVERITY_F_RULES else "medium"
        return "bug", sev
    if upper.startswith(("E", "W")):
        return "style", "low"
    return "style", "info"


def _default_ruff_suggestion(code: str, message: str) -> str:
    if code.startswith("S"):
        return "Replace the insecure pattern with a safe parameterized or validated alternative."
    if code.startswith("PERF"):
        return "Refactor this loop or expression to avoid unnecessary allocations or repeated work."
    if code == "B006":
        return "Use None as the default argument and initialize the mutable object inside the function."
    if code == "E722":
        return "Catch specific exception classes instead of using a bare except clause."
    return f"Address {code}: {message}"


def _map_bandit_severity(raw_severity: str) -> Severity:
    mapping: dict[str, Severity] = {
        "HIGH": "high",
        "MEDIUM": "medium",
        "LOW": "low",
    }
    return mapping.get((raw_severity or "").upper(), "medium")


def run_ruff(
    code: str,
    filename: str = "snippet.py",
    language: str | None = None,
) -> list[Finding]:
    """Run Ruff static analysis on Python code in an isolated temp file and return Findings."""
    if not is_python_target(filename, language) or not code.strip():
        return []

    try:
        ast.parse(code)
    except SyntaxError as exc:
        return [_syntax_error_finding(exc, source="ruff")]

    CACHE_TMP_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_temp_filename(filename)

    try:
        with tempfile.TemporaryDirectory(dir=CACHE_TMP_DIR) as tmp_dir:
            target = Path(tmp_dir) / safe_name
            target.write_text(code, encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "ruff",
                    "check",
                    "--select",
                    RUFF_RULES,
                    "--output-format",
                    "json",
                    "--no-cache",
                    str(target),
                ],
                capture_output=True,
                text=True,
                timeout=TOOL_TIMEOUT_SECONDS,
                check=False,
            )
    except subprocess.TimeoutExpired:
        return [
            _tool_failure_finding(
                "ruff",
                "Ruff analysis timed out",
                f"Ruff exceeded the {TOOL_TIMEOUT_SECONDS}s timeout while analyzing {safe_name}.",
            )
        ]
    except OSError as exc:
        return [
            _tool_failure_finding(
                "ruff",
                "Ruff execution failed",
                f"Could not run Ruff: {exc}",
            )
        ]

    if proc.returncode not in (0, 1) and not proc.stdout.strip():
        err_msg = (proc.stderr or "Ruff exited unexpectedly.").strip()
        return [_tool_failure_finding("ruff", "Ruff execution error", err_msg)]

    stdout = proc.stdout.strip()
    if not stdout:
        return []

    try:
        raw_items = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return [
            _tool_failure_finding(
                "ruff",
                "Ruff output parse error",
                f"Failed to parse Ruff JSON output: {exc}",
            )
        ]

    findings: list[Finding] = []
    for idx, item in enumerate(raw_items, start=1):
        rule_code = str(item.get("code") or "RUFF")
        message = str(item.get("message") or "Lint issue detected").strip()
        loc = item.get("location") or {}
        end_loc = item.get("end_location") or {}
        line_start = loc.get("row")
        line_end = end_loc.get("row") or line_start
        fix_obj = item.get("fix") or {}
        fix_message = fix_obj.get("message") if isinstance(fix_obj, dict) else None

        category, severity = _map_ruff_rule(rule_code)
        findings.append(
            Finding(
                id=f"ruff-{rule_code.lower()}-{idx}",
                category=category,
                severity=severity,
                title=f"{rule_code}: {message}",
                description=f"Ruff rule {rule_code} ({item.get('name', 'check')}): {message}.",
                line_start=line_start,
                line_end=line_end,
                suggestion=fix_message or _default_ruff_suggestion(rule_code, message),
                source="ruff",
            )
        )

    return findings


def run_bandit(
    code: str,
    filename: str = "snippet.py",
    language: str | None = None,
) -> list[Finding]:
    """Run Bandit security analysis on Python code in an isolated temp file and return Findings."""
    if not is_python_target(filename, language) or not code.strip():
        return []

    try:
        ast.parse(code)
    except SyntaxError as exc:
        return [_syntax_error_finding(exc, source="bandit")]

    CACHE_TMP_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_temp_filename(filename)

    try:
        with tempfile.TemporaryDirectory(dir=CACHE_TMP_DIR) as tmp_dir:
            target = Path(tmp_dir) / safe_name
            target.write_text(code, encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "bandit",
                    "-f",
                    "json",
                    "-q",
                    str(target),
                ],
                capture_output=True,
                text=True,
                timeout=TOOL_TIMEOUT_SECONDS,
                check=False,
            )
    except subprocess.TimeoutExpired:
        return [
            _tool_failure_finding(
                "bandit",
                "Bandit analysis timed out",
                f"Bandit exceeded the {TOOL_TIMEOUT_SECONDS}s timeout while analyzing {safe_name}.",
            )
        ]
    except OSError as exc:
        return [
            _tool_failure_finding(
                "bandit",
                "Bandit execution failed",
                f"Could not run Bandit: {exc}",
            )
        ]

    stdout = proc.stdout.strip()
    if not stdout:
        if proc.returncode not in (0, 1):
            err_msg = (proc.stderr or "Bandit exited unexpectedly.").strip()
            return [_tool_failure_finding("bandit", "Bandit execution error", err_msg)]
        return []

    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return [
            _tool_failure_finding(
                "bandit",
                "Bandit output parse error",
                f"Failed to parse Bandit JSON output: {exc}",
            )
        ]

    findings: list[Finding] = []
    for idx, item in enumerate(payload.get("results") or [], start=1):
        test_id = str(item.get("test_id") or "B000")
        issue_text = str(item.get("issue_text") or "Security issue detected").strip()
        line_range = item.get("line_range") or []
        line_num = item.get("line_number")
        line_start = min(line_range) if line_range else line_num
        line_end = max(line_range) if line_range else line_num
        confidence = item.get("issue_confidence", "MEDIUM")
        more_info = item.get("more_info", "")

        description = f"Bandit {test_id} (confidence: {confidence}): {issue_text}"
        if more_info:
            description = f"{description} ({more_info})"

        findings.append(
            Finding(
                id=f"bandit-{test_id.lower()}-{idx}",
                category="security",
                severity=_map_bandit_severity(str(item.get("issue_severity", "MEDIUM"))),
                title=f"{test_id}: {issue_text}",
                description=description,
                line_start=line_start,
                line_end=line_end,
                suggestion="Review this security pattern and replace with a safe, validated alternative.",
                source="bandit",
            )
        )

    return findings
