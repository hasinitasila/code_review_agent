import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND_DIR / ".env"

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


class Settings(BaseModel):
    """Application settings loaded from backend/.env and environment variables."""

    app_name: str = "Code Review Agent"
    frontend_origin: str = "http://localhost:5173"
    llm_provider: Literal["gemini", "mock"] = "mock"
    gemini_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_fallback_model: str = ""
    llm_timeout_seconds: int = Field(default=30, ge=1, le=300)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_base_seconds: float = Field(default=2.0, ge=0.1, le=15.0)
    max_code_chars: int = Field(default=20000, ge=100, le=500000)

    # Agent budget & safety limits
    max_llm_calls_per_review: int = Field(default=10, ge=1, le=50)
    max_chunks_reviewed: int = Field(default=6, ge=1, le=30)
    agent_timeout_seconds: int = Field(default=30, ge=5, le=180)
    review_timeout_seconds: int = Field(default=120, ge=10, le=600)
    review_cooldown_seconds: float = Field(default=3.0, ge=0.0, le=60.0)

    # Dev-only mock failure simulation (comma-separated agent names, honored only in mock mode)
    mock_fail_agents: list[str] = Field(default_factory=list)

    @field_validator("llm_provider", mode="before")
    @classmethod
    def normalize_provider(cls, value: object) -> str:
        if not isinstance(value, str):
            return "mock"
        cleaned = value.strip().lower()
        return cleaned if cleaned in ("gemini", "mock") else "mock"

    @field_validator("gemini_api_key", "gemini_fallback_model", mode="before")
    @classmethod
    def strip_optional_str(cls, value: object) -> str:
        return value.strip() if isinstance(value, str) else ""

    @field_validator("gemini_model", mode="before")
    @classmethod
    def default_model_if_empty(cls, value: object) -> str:
        if isinstance(value, str) and value.strip():
            return value.strip()
        return DEFAULT_GEMINI_MODEL

    @field_validator("mock_fail_agents", mode="before")
    @classmethod
    def parse_mock_fail_agents(cls, value: object) -> list[str]:
        if isinstance(value, list):
            return [str(v).strip().lower() for v in value if str(v).strip()]
        if isinstance(value, str):
            return [part.strip().lower() for part in value.split(",") if part.strip()]
        return []

    @property
    def key_configured(self) -> bool:
        """Return True when a non-empty Gemini API key is present."""
        return bool(self.gemini_api_key)

    @property
    def mock_mode(self) -> bool:
        """Use mock mode when configured as mock or when Gemini lacks a key."""
        return self.llm_provider == "mock" or not self.key_configured

    @property
    def effective_provider(self) -> Literal["gemini", "mock"]:
        """Return the provider that will actually serve requests."""
        return "mock" if self.mock_mode else "gemini"


def load_settings() -> Settings:
    """Load settings from backend/.env without failing if a key is missing."""
    load_dotenv(dotenv_path=ENV_FILE, override=False)
    return Settings(
        app_name=os.getenv("APP_NAME", "Code Review Agent"),
        frontend_origin=os.getenv("FRONTEND_ORIGIN", "http://localhost:5173"),
        llm_provider=os.getenv("LLM_PROVIDER", "mock"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", ""),
        llm_timeout_seconds=int(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
        llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        llm_retry_base_seconds=float(os.getenv("LLM_RETRY_BASE_SECONDS", "2")),
        max_code_chars=int(os.getenv("MAX_CODE_CHARS", "20000")),
        max_llm_calls_per_review=int(os.getenv("MAX_LLM_CALLS_PER_REVIEW", "10")),
        max_chunks_reviewed=int(os.getenv("MAX_CHUNKS_REVIEWED", "6")),
        agent_timeout_seconds=int(os.getenv("AGENT_TIMEOUT_SECONDS", "30")),
        review_timeout_seconds=int(os.getenv("REVIEW_TIMEOUT_SECONDS", "120")),
        review_cooldown_seconds=float(os.getenv("REVIEW_COOLDOWN_SECONDS", "3")),
        mock_fail_agents=os.getenv("MOCK_FAIL_AGENTS", ""),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return load_settings()
