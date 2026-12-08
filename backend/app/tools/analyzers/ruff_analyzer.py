"""Ruff static analyzer wrapper."""

from __future__ import annotations

from app.schemas import Finding
from app.tools.static_analysis import run_ruff


class RuffAnalyzer:
    """Analyzer wrapping Ruff for Python code."""

    name = "ruff"
    tool_name = "run_ruff"
    languages = {"python"}

    def __init__(self) -> None:
        self.last_warnings: list[str] = []

    def is_available(self) -> bool:
        return True

    def run(self, code: str, filename: str = "snippet.py") -> list[Finding]:
        self.last_warnings = []
        return run_ruff(code, filename=filename, language="python")
