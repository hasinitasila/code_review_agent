from pathlib import Path
from typing import Iterator

import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolate_review_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Path]:
    """Ensure every test uses an isolated temporary SQLite DB instead of backend/data/reviews.db."""
    db_file = tmp_path / "reviews.db"
    monkeypatch.setenv("REVIEW_DB_PATH", str(db_file))
    get_settings.cache_clear()
    try:
        yield db_file
    finally:
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def disable_real_eslint_in_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep pytest independent of local Node/ESLint installations."""
    monkeypatch.setattr("app.tools.analyzers.eslint_analyzer.shutil.which", lambda _: None)


@pytest.fixture(autouse=True)
def fast_test_defaults(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Use mock LLM, zero cooldown/stagger, and zero mock delay by default without overriding explicit test settings."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("REVIEW_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("SPECIALIST_STAGGER_SECONDS", "0")
    monkeypatch.setenv("BATCH_FILE_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("LLM_RETRY_BASE_SECONDS", "0.1")

    from app.llm.mock_client import MockLLMClient

    def _fast_mock_client(*args, **kwargs):
        kwargs.setdefault("delay_seconds", 0.0)
        return MockLLMClient(*args, **kwargs)

    monkeypatch.setattr("app.llm.factory.MockLLMClient", _fast_mock_client)
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()
