from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base exception for LLM client failures with a safe, user-facing message."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class LLMConfigurationError(LLMError):
    """Raised when the LLM provider is misconfigured or the API key is invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=401)


class LLMRateLimitError(LLMError):
    """Raised when the LLM provider rejects a request due to rate or quota limits."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=429)


class LLMTimeoutError(LLMError):
    """Raised when the LLM provider does not respond within the configured timeout."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=504)


class LLMResponseError(LLMError):
    """Raised when the LLM returns an empty or invalid structured response."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=502)


class LLMClient(ABC):
    """Abstract base interface for text and structured JSON generation."""

    provider_name: str
    model_name: str

    @abstractmethod
    def generate_text(self, system: str, prompt: str) -> str:
        """Generate a plain-text response given system instructions and a prompt."""

    @abstractmethod
    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        """Generate and validate a response conforming to the given Pydantic schema."""
