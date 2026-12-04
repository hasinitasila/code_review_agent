from abc import ABC, abstractmethod
from typing import Optional, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base exception for LLM client failures with a safe, user-facing message."""

    def __init__(
        self,
        message: str,
        status_code: int = 502,
        retry_after_seconds: Optional[float] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class LLMConfigurationError(LLMError):
    """Raised when the LLM provider is misconfigured or the API key is invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=401)


class LLMRateLimitError(LLMError):
    """Raised when the LLM provider rejects a request due to rate or quota limits."""

    def __init__(
        self,
        message: str,
        retry_after_seconds: Optional[float] = None,
    ) -> None:
        super().__init__(
            message,
            status_code=429,
            retry_after_seconds=retry_after_seconds,
        )


class LLMTimeoutError(LLMError):
    """Raised when the LLM provider does not respond within the configured timeout."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=504)


class LLMResponseError(LLMError):
    """Raised when the LLM returns an empty or invalid structured response."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=502)


class LLMCancelledError(LLMError):
    """Raised when an in-flight or retrying LLM call is aborted due to client disconnect."""

    def __init__(self, message: str = "Review cancelled by client disconnect.") -> None:
        super().__init__(message, status_code=499)


def is_transient_error(exc: Exception) -> bool:
    """Return True only for transient HTTP 503/500/429 and timeout errors."""
    if isinstance(exc, (LLMTimeoutError, LLMRateLimitError)):
        return True
    if isinstance(exc, (LLMConfigurationError, LLMResponseError, LLMCancelledError)):
        return False
    if isinstance(exc, LLMError):
        return exc.status_code in (429, 500, 503, 504)
    return False


class LLMClient(ABC):
    """Abstract base interface for text and structured JSON generation."""

    provider_name: str
    model_name: str
    handles_retries: bool = False

    @abstractmethod
    def generate_text(self, system: str, prompt: str) -> str:
        """Generate a plain-text response given system instructions and a prompt."""

    @abstractmethod
    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        """Generate and validate a response conforming to the given Pydantic schema."""
