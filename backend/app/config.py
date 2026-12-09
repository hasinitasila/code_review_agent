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
    specialist_concurrency: int = Field(default=2, ge=1, le=4)
    specialist_stagger_seconds: float = Field(default=0.5, ge=0.0, le=10.0)

    # Dev-only mock failure simulation (comma-separated agent names, honored only in mock mode)
    mock_fail_agents: list[str] = Field(default_factory=list)

    # SQLite review history database path (defaults to backend/data/reviews.db when empty)
    review_db_path: str = ""

    # Optional Semgrep analyzer (off by default; can be unreliable on native Windows)
    semgrep_enabled: bool = False

    # Optional LLM pricing ($ per 1M tokens) for estimated run cost
    llm_price_input_per_mtok: float | None = Field(default=None, ge=0.0)
    llm_price_output_per_mtok: float | None = Field(default=None, ge=0.0)
    context_max_chars: int = Field(default=2500, ge=200, le=20000)

    # Batch review, zip extraction, and GitHub fetch limits
    max_files_per_batch: int = Field(default=10, ge=1, le=50)
    max_zip_bytes: int = Field(default=2_000_000, ge=1024, le=20_000_000)
    max_zip_entries: int = Field(default=500, ge=1, le=5000)
    max_uncompressed_total_bytes: int = Field(default=5_000_000, ge=1024, le=50_000_000)
    max_compression_ratio: int = Field(default=100, ge=2, le=1000)
    max_llm_calls_per_batch: int = Field(default=40, ge=1, le=200)
    batch_timeout_seconds: int = Field(default=600, ge=10, le=3600)
    batch_file_cooldown_seconds: float = Field(default=2.0, ge=0.0, le=30.0)
    github_fetch_enabled: bool = True
    github_fetch_timeout_seconds: int = Field(default=10, ge=1, le=60)
    github_max_bytes: int = Field(default=1_000_000, ge=1024, le=10_000_000)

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
        specialist_concurrency=int(os.getenv("SPECIALIST_CONCURRENCY", "2")),
        specialist_stagger_seconds=float(os.getenv("SPECIALIST_STAGGER_SECONDS", "0.5")),
        mock_fail_agents=os.getenv("MOCK_FAIL_AGENTS", ""),
        review_db_path=os.getenv("REVIEW_DB_PATH", ""),
        semgrep_enabled=os.getenv("SEMGREP_ENABLED", "false").strip().lower()
        in {"1", "true", "yes", "on"},
        llm_price_input_per_mtok=(
            float(os.getenv("LLM_PRICE_INPUT_PER_MTOK", "").strip())
            if os.getenv("LLM_PRICE_INPUT_PER_MTOK", "").strip()
            else None
        ),
        llm_price_output_per_mtok=(
            float(os.getenv("LLM_PRICE_OUTPUT_PER_MTOK", "").strip())
            if os.getenv("LLM_PRICE_OUTPUT_PER_MTOK", "").strip()
            else None
        ),
        context_max_chars=int(os.getenv("CONTEXT_MAX_CHARS", "2500")),
        max_files_per_batch=int(os.getenv("MAX_FILES_PER_BATCH", "10")),
        max_zip_bytes=int(os.getenv("MAX_ZIP_BYTES", "2000000")),
        max_zip_entries=int(os.getenv("MAX_ZIP_ENTRIES", "500")),
        max_uncompressed_total_bytes=int(os.getenv("MAX_UNCOMPRESSED_TOTAL_BYTES", "5000000")),
        max_compression_ratio=int(os.getenv("MAX_COMPRESSION_RATIO", "100")),
        max_llm_calls_per_batch=int(os.getenv("MAX_LLM_CALLS_PER_BATCH", "40")),
        batch_timeout_seconds=int(os.getenv("BATCH_TIMEOUT_SECONDS", "600")),
        batch_file_cooldown_seconds=float(os.getenv("BATCH_FILE_COOLDOWN_SECONDS", "2")),
        github_fetch_enabled=os.getenv("GITHUB_FETCH_ENABLED", "true").strip().lower()
        in {"1", "true", "yes", "on"},
        github_fetch_timeout_seconds=int(os.getenv("GITHUB_FETCH_TIMEOUT_SECONDS", "10")),
        github_max_bytes=int(os.getenv("GITHUB_MAX_BYTES", "1000000")),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return load_settings()
