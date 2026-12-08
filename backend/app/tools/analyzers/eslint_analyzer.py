"""ESLint + TypeScript + Security analyzer for JavaScript and TypeScript."""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from pathlib import Path

from app.config import BACKEND_DIR
from app.schemas import Category, Finding, Severity

ESLINT_DIR = BACKEND_DIR / "tools" / "eslint"
ESLINT_CLI_JS = ESLINT_DIR / "node_modules" / "eslint" / "bin" / "eslint.js"
ESLINT_TMP_ROOT = ESLINT_DIR / ".tmp_runs"
ESLINT_TIMEOUT_SECONDS = 20

_BUG_RULES = {
    "no-undef",
    "no-unused-vars",
    "@typescript-eslint/no-unused-vars",
    "eqeqeq",
    "no-eval",
    "no-implied-eval",
    "no-new-func",
    "@typescript-eslint/no-explicit-any",
}

_SECURITY_RULES = {
    "no-eval",
    "no-implied-eval",
    "no-new-func",
}


def _map_eslint_rule(rule_id: str | None, eslint_severity: int) -> tuple[Category, Severity]:
    rule = (rule_id or "").strip()
    if rule.startswith("security/") or rule in _SECURITY_RULES:
        sev: Severity = "high" if eslint_severity >= 2 else "medium"
        return "security", sev
    if rule in _BUG_RULES:
        sev = "high" if eslint_severity >= 2 else "medium"
        return "bug", sev
    return "style", "medium" if eslint_severity >= 2 else "low"


def _clamp_line(value: object, max_line: int) -> int | None:
    if not isinstance(value, int) or value < 1:
        return None
    return min(value, max(1, max_line))


def parse_eslint_json(raw_json: str, line_count: int) -> list[Finding]:
    """Parse ESLint --format json output into Finding objects."""
    if not raw_json or not raw_json.strip():
        return []
    parsed = json.loads(raw_json)
    if not isinstance(parsed, list):
        return []

    findings: list[Finding] = []
    idx = 0
    safe_max = max(1, line_count)

    for file_entry in parsed:
        if not isinstance(file_entry, dict):
            continue
        for msg in file_entry.get("messages") or []:
            if not isinstance(msg, dict):
                continue
            idx += 1
            rule_id = msg.get("ruleId") or "eslint-parse"
            message = str(msg.get("message") or "ESLint issue detected").strip()
            eslint_sev = int(msg.get("severity") or 1)
            category, severity = _map_eslint_rule(msg.get("ruleId"), eslint_sev)

            line_start = _clamp_line(msg.get("line"), safe_max)
            raw_end = msg.get("endLine")
            line_end = _clamp_line(raw_end, safe_max) if raw_end is not None else line_start
            if line_start is not None and line_end is not None and line_end < line_start:
                line_end = line_start

            findings.append(
                Finding(
                    id=f"eslint-{str(rule_id).replace('/', '-').replace('@', '')}-{idx}",
                    category=category,
                    severity=severity,
                    title=f"{rule_id}: {message}",
                    description=f"ESLint rule {rule_id}: {message}",
                    line_start=line_start,
                    line_end=line_end,
                    suggestion=f"Address ESLint rule '{rule_id}' ({message}).",
                    source="eslint",
                )
            )
    return findings


def _safe_js_ts_filename(filename: str) -> str:
    ext = Path(filename or "snippet.js").suffix.lower()
    if ext not in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
        ext = ".js"
    return f"target_{uuid.uuid4().hex[:10]}{ext}"


class ESLintAnalyzer:
    """Analyzer running isolated ESLint inside backend/tools/eslint/.tmp_runs."""

    name = "eslint"
    tool_name = "run_eslint"
    languages = {"javascript", "typescript"}

    def __init__(self) -> None:
        self.last_warnings: list[str] = []

    def is_available(self) -> bool:
        return bool(shutil.which("node")) and ESLINT_CLI_JS.is_file()

    def run(self, code: str, filename: str = "snippet.js") -> list[Finding]:
        self.last_warnings = []
        if not code.strip():
            return []

        node_bin = shutil.which("node")
        if not node_bin or not ESLINT_CLI_JS.is_file():
            self.last_warnings.append(
                "ESLint not available: run npm install in backend/tools/eslint"
            )
            return []

        run_dir = ESLINT_TMP_ROOT / uuid.uuid4().hex[:12]
        safe_name = _safe_js_ts_filename(filename)
        target_path = run_dir / safe_name

        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            target_path.write_text(code, encoding="utf-8")

            proc = subprocess.run(
                [
                    node_bin,
                    str(ESLINT_CLI_JS),
                    "--format",
                    "json",
                    "--no-color",
                    str(target_path),
                ],
                cwd=str(ESLINT_DIR),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=ESLINT_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self.last_warnings.append(
                f"ESLint timed out after {ESLINT_TIMEOUT_SECONDS}s; continuing without ESLint findings."
            )
            return []
        except OSError as exc:
            self.last_warnings.append(f"ESLint execution failed: {exc}")
            return []
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)

        stdout = (proc.stdout or "").strip()
        if not stdout:
            if proc.returncode not in (0, 1):
                err_msg = (proc.stderr or "ESLint exited unexpectedly.").strip()
                self.last_warnings.append(f"ESLint failed: {err_msg}")
            return []

        try:
            return parse_eslint_json(stdout, line_count=len(code.splitlines()))
        except json.JSONDecodeError as exc:
            self.last_warnings.append(f"ESLint returned invalid JSON: {exc}")
            return []
