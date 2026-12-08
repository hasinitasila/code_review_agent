"""Registry mapping languages to static analyzers."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.tools.analyzers.bandit_analyzer import BanditAnalyzer
from app.tools.analyzers.base import Analyzer
from app.tools.analyzers.eslint_analyzer import ESLintAnalyzer
from app.tools.analyzers.ruff_analyzer import RuffAnalyzer
from app.tools.analyzers.semgrep_analyzer import SemgrepAnalyzer
from app.tools.language import normalize_language


def get_analyzers_for(
    language: str,
    settings: Settings | None = None,
) -> list[Analyzer]:
    """Return ordered list of static analyzers applicable to `language`."""
    cfg = settings or get_settings()
    norm = normalize_language(language) or "other"

    candidates: list[Analyzer] = [
        RuffAnalyzer(),
        BanditAnalyzer(),
        ESLintAnalyzer(),
    ]
    if cfg.semgrep_enabled:
        candidates.append(SemgrepAnalyzer(enabled=True))

    return [analyzer for analyzer in candidates if norm in analyzer.languages]
