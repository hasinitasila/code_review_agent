"""Protocol and shared types for pluggable language static analyzers."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.schemas import Finding


@runtime_checkable
class Analyzer(Protocol):
    """Protocol implemented by static analysis tool wrappers."""

    name: str
    tool_name: str
    languages: set[str]

    def is_available(self) -> bool:
        """Return True if the underlying binary/package is ready to run."""
        ...

    def run(self, code: str, filename: str = "snippet") -> list[Finding]:
        """Run static analysis on code and return structured Findings."""
        ...
