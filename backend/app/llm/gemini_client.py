import json
import re
from typing import TypeVar

import httpx2
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.llm.base import (
    LLMClient,
    LLMConfigurationError,
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)

T = TypeVar("T", bound=BaseModel)

MAX_JSON_RETRIES = 2


def _strip_json_fences(raw_text: str) -> str:
    """Remove optional Markdown code fences around JSON responses."""
    cleaned = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL)
    return fence_match.group(1).strip() if fence_match else cleaned


class GeminiLLMClient(LLMClient):
    """LLM client backed by the official Google GenAI SDK."""

    provider_name = "gemini"

    def __init__(self, api_key: str, model: str, timeout_seconds: int = 30) -> None:
        if not api_key or not api_key.strip():
            raise LLMConfigurationError(
                "GEMINI_API_KEY is missing. Add your key to backend/.env or switch LLM_PROVIDER=mock."
            )
        self._api_key = api_key.strip()
        self.model_name = model
        self._timeout_seconds = timeout_seconds
        self._client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(timeout=timeout_seconds * 1000),
        )

    def _sanitize(self, text: str) -> str:
        if self._api_key and self._api_key in text:
            return text.replace(self._api_key, "[REDACTED]")
        return text

    def _call_gemini(
        self,
        contents: str,
        config: types.GenerateContentConfig,
    ) -> str:
        try:
            response = self._client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=config,
            )
        except (httpx2.TimeoutException, TimeoutError) as exc:
            raise LLMTimeoutError(
                f"Gemini request timed out after {self._timeout_seconds}s. Please try again."
            ) from exc
        except errors.APIError as exc:
            raise self._map_api_error(exc) from exc
        except httpx2.HTTPError as exc:
            raise LLMError(
                f"Network error while contacting Gemini: {self._sanitize(str(exc))}"
            ) from exc
        except Exception as exc:
            raise LLMError(
                f"Unexpected Gemini client failure: {self._sanitize(str(exc))}"
            ) from exc

        text = (response.text or "").strip()
        if not text:
            raise LLMResponseError("Gemini returned an empty response.")
        return text

    def _map_api_error(self, exc: errors.APIError) -> LLMError:
        code = getattr(exc, "code", None)
        status = str(getattr(exc, "status", "") or "").upper()
        raw_message = self._sanitize(str(getattr(exc, "message", "") or str(exc)))
        lowered = raw_message.lower()

        if code == 429 or "RESOURCE_EXHAUSTED" in status or "rate limit" in lowered or "quota" in lowered:
            return LLMRateLimitError(
                "Gemini rate limit or quota exceeded (429). Wait briefly and try again."
            )
        if (
            code in (401, 403)
            or "API_KEY_INVALID" in raw_message
            or "api key" in lowered
            or "permission_denied" in status
        ):
            return LLMConfigurationError(
                "Gemini API key is invalid or unauthorized. Verify GEMINI_API_KEY in backend/.env."
            )
        if code == 504 or "DEADLINE_EXCEEDED" in status:
            return LLMTimeoutError(
                f"Gemini server timed out before completing the request ({self._timeout_seconds}s limit)."
            )
        return LLMError(f"Gemini API error (status {code or 'unknown'}): {raw_message}")

    def generate_text(self, system: str, prompt: str) -> str:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.2,
        )
        return self._call_gemini(contents=prompt, config=config)

    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=schema,
        )

        current_prompt = prompt
        last_error = "Unknown JSON validation error"

        for attempt in range(MAX_JSON_RETRIES + 1):
            raw_text = self._call_gemini(contents=current_prompt, config=config)
            cleaned = _strip_json_fences(raw_text)
            try:
                return schema.model_validate_json(cleaned)
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_error = str(exc)
                if attempt == MAX_JSON_RETRIES:
                    break
                schema_hint = json.dumps(schema.model_json_schema(), indent=2)
                current_prompt = (
                    f"{prompt}\n\n"
                    "Your previous response did not match the required JSON schema.\n"
                    f"Validation error:\n{last_error}\n\n"
                    f"Previous invalid output:\n{cleaned[:1200]}\n\n"
                    f"Return ONLY valid JSON matching this schema:\n{schema_hint}"
                )

        raise LLMResponseError(
            f"Gemini failed to produce valid {schema.__name__} JSON after {MAX_JSON_RETRIES + 1} attempts: {last_error}"
        )
