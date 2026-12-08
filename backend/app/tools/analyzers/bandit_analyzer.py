"""Bandit security analyzer wrapper."""

from __future__ import annotations

from app.schemas import Finding
from app.tools.static_analysis import run_bandit


class BanditAnalyzer:
    """Analyzer wrapping Bandit for Python code."""

    name = "bandit"
    tool_name = "run_bandit"
    languages = {"python"}

    def __init__(self) -> None:
        self.last_warnings: list[str] = []

    def is_available(self) -> bool:
        return True

    def run(self, code: str, filename: str = "snippet.py") -> list[Finding]:
        self.last_warnings = []
        return run_bandit(code, filename=filename, language="python")
