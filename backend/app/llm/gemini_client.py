import json
import re
from typing import Callable, Optional, TypeVar

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.llm.base import (
    LLMCancelledError,
    LLMClient,
    LLMConfigurationError,
    LLMError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.llm.retry import get_retry_context, run_with_transient_retry

T = TypeVar("T", bound=BaseModel)

MAX_JSON_RETRIES = 2
_RETRY_HINT_RE = re.compile(
    r"(?:retry(?:\s+after|\s+in)?|retryDelay[\"']?\s*:\s*[\"']?)\s*(\d+(?:\.\d+)?)\s*s?",
    flags=re.IGNORECASE,
)


def _strip_json_fences(raw_text: str) -> str:
    """Remove optional Markdown code fences around JSON responses."""
    cleaned = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL)
    return fence_match.group(1).strip() if fence_match else cleaned


def _extract_retry_delay_seconds(exc: errors.APIError) -> Optional[float]:
    """Extract a server-suggested retry delay (in seconds) from a 429 APIError if present."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers:
        retry_after = headers.get("Retry-After") or headers.get("retry-after")
        if retry_after:
            try:
                val = float(str(retry_after).strip())
                if val > 0:
                    return val
            except ValueError:
                pass

    details = getattr(exc, "details", None)
    if isinstance(details, dict):
        err_obj = details.get("error") if isinstance(details.get("error"), dict) else details
        err_details = err_obj.get("details") if isinstance(err_obj, dict) else None
        if isinstance(err_details, list):
            for entry in err_details:
                if isinstance(entry, dict) and "retryDelay" in entry:
                    match = re.search(r"(\d+(?:\.\d+)?)", str(entry["retryDelay"]))
                    if match:
                        return float(match.group(1))

    combined = f"{getattr(exc, 'message', '') or ''} {details or ''}"
    match = _RETRY_HINT_RE.search(combined)
    if match:
        return float(match.group(1))

    return None


class GeminiLLMClient(LLMClient):
    """LLM client backed by the official Google GenAI SDK with resilient retry/backoff."""

    provider_name = "gemini"
    handles_retries = True

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: int = 30,
        max_retries: int = 2,
        retry_base_seconds: float = 2.0,
        fallback_model: str = "",
        sleep_fn: Optional[Callable[[float], None]] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise LLMConfigurationError(
                "GEMINI_API_KEY is missing. Add your key to backend/.env or switch LLM_PROVIDER=mock."
            )
        self._api_key = api_key.strip()
        self.model_name = model
        self._fallback_model = fallback_model.strip()
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._retry_base_seconds = retry_base_seconds
        self._sleep_fn = sleep_fn
        self._client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(
                timeout=timeout_seconds * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def _sanitize(self, text: str) -> str:
        if self._api_key and self._api_key in text:
            return text.replace(self._api_key, "[REDACTED]")
        return text

    def _single_call_gemini(
        self,
        model_name: str,
        contents: str,
        config: types.GenerateContentConfig,
    ) -> str:
        try:
            response = self._client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise LLMTimeoutError(
                f"Gemini request timed out after {self._timeout_seconds}s. Please try again."
            ) from exc
        except errors.APIError as exc:
            raise self._map_api_error(exc) from exc
        except httpx.HTTPError as exc:
            raise LLMError(
                f"Network error while contacting Gemini: {self._sanitize(str(exc))}",
                status_code=503,
            ) from exc
        except Exception as exc:
            raise LLMError(
                f"Unexpected Gemini client failure: {self._sanitize(str(exc))}"
            ) from exc

        usage = getattr(response, "usage_metadata", None)
        if usage is not None:
            ctx = get_retry_context()
            if ctx.on_usage is not None:
                ctx.on_usage(
                    getattr(usage, "prompt_token_count", None),
                    getattr(usage, "candidates_token_count", None),
                )

        text = (response.text or "").strip()
        if not text:
            raise LLMResponseError("Gemini returned an empty response.")
        return text

    def _call_gemini(
        self,
        contents: str,
        config: types.GenerateContentConfig,
    ) -> str:
        ctx = get_retry_context()
        try:
            return run_with_transient_retry(
                lambda: self._single_call_gemini(self.model_name, contents, config),
                max_retries=self._max_retries,
                base_seconds=self._retry_base_seconds,
                label="Gemini",
                sleep_fn=self._sleep_fn,
            )
        except LLMCancelledError:
            raise
        except LLMError as exc:
            can_fallback = (
                bool(self._fallback_model)
                and self._fallback_model != self.model_name
                and exc.status_code in (503, 429)
                and not (ctx.cancel_event is not None and ctx.cancel_event.is_set())
            )
            if not can_fallback:
                raise

            if ctx.on_warning is not None:
                ctx.on_warning(
                    f"Primary model {self.model_name} unavailable ({exc.status_code}), "
                    f"trying fallback model {self._fallback_model}."
                )
            return self._single_call_gemini(self._fallback_model, contents, config)

    def _map_api_error(self, exc: errors.APIError) -> LLMError:
        code = getattr(exc, "code", None)
        status = str(getattr(exc, "status", "") or "").upper()
        raw_message = self._sanitize(str(getattr(exc, "message", "") or str(exc)))
        lowered = raw_message.lower()

        if (
            code in (401, 403)
            or "API_KEY_INVALID" in raw_message
            or "api key" in lowered
            or "permission_denied" in status
        ):
            return LLMConfigurationError(
                "Gemini API key is invalid or unauthorized. Verify GEMINI_API_KEY in backend/.env."
            )
        if (
            code == 429
            or "RESOURCE_EXHAUSTED" in status
            or "rate limit" in lowered
            or "quota" in lowered
        ):
            retry_hint = _extract_retry_delay_seconds(exc)
            return LLMRateLimitError(
                "Gemini rate limit or quota exceeded (429). Wait briefly and try again.",
                retry_after_seconds=retry_hint,
            )
        if code == 503 or "UNAVAILABLE" in status or "high demand" in lowered:
            return LLMError(
                f"Gemini is temporarily busy (503): {raw_message}",
                status_code=503,
            )
        if code == 500 or "INTERNAL" in status:
            return LLMError(
                f"Gemini encountered an internal server error (500): {raw_message}",
                status_code=500,
            )
        if code == 504 or "DEADLINE_EXCEEDED" in status:
            return LLMTimeoutError(
                f"Gemini server timed out before completing the request ({self._timeout_seconds}s limit)."
            )
        if code == 400:
            return LLMError(
                f"Gemini rejected the request (400): {raw_message}",
                status_code=400,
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
