from app.config import Settings, get_settings
from app.llm.base import LLMClient
from app.llm.gemini_client import GeminiLLMClient
from app.llm.mock_client import MockLLMClient


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    """Return the configured LLM client, falling back to MockLLMClient when appropriate."""
    cfg = settings or get_settings()
    if cfg.mock_mode:
        return MockLLMClient()
    return GeminiLLMClient(
        api_key=cfg.gemini_api_key,
        model=cfg.gemini_model,
        timeout_seconds=cfg.llm_timeout_seconds,
    )
