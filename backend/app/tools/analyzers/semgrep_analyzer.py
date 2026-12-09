"""Optional Semgrep analyzer (disabled by default via SEMGREP_ENABLED=false)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.schemas import Category, Finding, Severity

CACHE_TMP_DIR = Path(__file__).resolve().parents[4] / ".cache" / "tmp"
SEMGREP_TIMEOUT_SECONDS = 25


class SemgrepAnalyzer:
    """Optional multi-language Semgrep analyzer gated behind SEMGREP_ENABLED."""

    name = "semgrep"
    tool_name = "run_semgrep"
    languages = {"python", "javascript", "typescript"}

    def __init__(self, enabled: bool = False) -> None:
        self._enabled = enabled
        self.last_warnings: list[str] = []

    def is_available(self) -> bool:
        return self._enabled and bool(shutil.which("semgrep"))

    def run(self, code: str, filename: str = "snippet") -> list[Finding]:
        self.last_warnings = []
        if not self._enabled or not code.strip():
            return []

        semgrep_bin = shutil.which("semgrep")
        if not semgrep_bin:
            self.last_warnings.append(
                "Semgrep is enabled (SEMGREP_ENABLED=true) but 'semgrep' was not found on PATH; skipping."
            )
            return []

        CACHE_TMP_DIR.mkdir(parents=True, exist_ok=True)
        raw_name = Path(filename or "snippet.py").name
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name).lstrip(".") or "snippet.py"

        try:
            with tempfile.TemporaryDirectory(dir=CACHE_TMP_DIR) as tmp_dir:
                target = Path(tmp_dir) / safe_name
                target.write_text(code, encoding="utf-8")
                proc = subprocess.run(
                    [
                        semgrep_bin,
                        "scan",
                        "--config",
                        "auto",
                        "--json",
                        "--quiet",
                        str(target),
                    ],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=SEMGREP_TIMEOUT_SECONDS,
                    check=False,
                )
        except (subprocess.TimeoutExpired, OSError) as exc:
            self.last_warnings.append(f"Semgrep execution skipped: {exc}")
            return []

        stdout = (proc.stdout or "").strip()
        if not stdout:
            return []

        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError as exc:
            self.last_warnings.append(f"Semgrep returned invalid JSON: {exc}")
            return []

        findings: list[Finding] = []
        max_line = max(1, len(code.splitlines()))
        for idx, item in enumerate(payload.get("results") or [], start=1):
            extra = item.get("extra") or {}
            raw_sev = str(extra.get("severity") or "WARNING").upper()
            sev: Severity = (
                "high"
                if raw_sev == "ERROR"
                else ("medium" if raw_sev == "WARNING" else "low")
            )
            check_id = str(item.get("check_id") or "semgrep")
            cat: Category = "security" if "security" in check_id.lower() else "bug"
            start_line = (item.get("start") or {}).get("line")
            end_line = (item.get("end") or {}).get("line") or start_line
            if isinstance(start_line, int):
                start_line = min(max(1, start_line), max_line)
            if isinstance(end_line, int):
                end_line = min(max(1, end_line), max_line)

            findings.append(
                Finding(
                    id=f"semgrep-{idx}",
                    category=cat,
                    severity=sev,
                    title=f"{check_id}: {extra.get('message', 'Semgrep finding')}",
                    description=str(extra.get("message") or "Semgrep rule match."),
                    line_start=start_line,
                    line_end=end_line,
                    suggestion="Review and remediate the flagged pattern.",
                    source="semgrep",
                )
            )
        return findings
