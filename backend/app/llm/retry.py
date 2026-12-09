from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import random
import threading
import time
from typing import Callable, Iterator, Optional, TypeVar

from app.llm.base import LLMCancelledError, LLMTimeoutError, is_transient_error

R = TypeVar("R")

MAX_SINGLE_RETRY_WAIT_SECONDS = 15.0


@dataclass(frozen=True)
class RetryRuntimeContext:
    """Per-review runtime hooks for cancellation, live retry warnings, and deadlines."""

    cancel_event: Optional[threading.Event] = None
    on_warning: Optional[Callable[[str], None]] = None
    on_rate_limit: Optional[Callable[[float], None]] = None
    on_usage: Optional[Callable[[Optional[int], Optional[int]], None]] = None
    on_retry: Optional[Callable[[int], None]] = None
    deadline_monotonic: Optional[float] = None
    sleep_fn: Optional[Callable[[float], None]] = None


_RETRY_CONTEXT: ContextVar[RetryRuntimeContext] = ContextVar(
    "llm_retry_runtime_context",
    default=RetryRuntimeContext(),
)


def get_retry_context() -> RetryRuntimeContext:
    """Return the active RetryRuntimeContext for the current execution flow."""
    return _RETRY_CONTEXT.get()


@contextmanager
def retry_context(
    *,
    cancel_event: Optional[threading.Event] = None,
    on_warning: Optional[Callable[[str], None]] = None,
    on_rate_limit: Optional[Callable[[float], None]] = None,
    on_usage: Optional[Callable[[Optional[int], Optional[int]], None]] = None,
    on_retry: Optional[Callable[[int], None]] = None,
    deadline_monotonic: Optional[float] = None,
    sleep_fn: Optional[Callable[[float], None]] = None,
) -> Iterator[None]:
    """Bind cancellation, warning, and deadline hooks for nested LLM calls."""
    current = _RETRY_CONTEXT.get()
    updated = RetryRuntimeContext(
        cancel_event=cancel_event if cancel_event is not None else current.cancel_event,
        on_warning=on_warning if on_warning is not None else current.on_warning,
        on_rate_limit=(
            on_rate_limit if on_rate_limit is not None else current.on_rate_limit
        ),
        on_usage=on_usage if on_usage is not None else current.on_usage,
        on_retry=on_retry if on_retry is not None else current.on_retry,
        deadline_monotonic=(
            deadline_monotonic
            if deadline_monotonic is not None
            else current.deadline_monotonic
        ),
        sleep_fn=sleep_fn if sleep_fn is not None else current.sleep_fn,
    )
    token = _RETRY_CONTEXT.set(updated)
    try:
        yield
    finally:
        _RETRY_CONTEXT.reset(token)


def _format_wait_seconds(wait_seconds: float) -> str:
    rounded = round(wait_seconds)
    if abs(wait_seconds - rounded) < 0.35 and rounded >= 1:
        return f"{rounded}s"
    return f"{wait_seconds:.1f}s"


def _sleep_or_cancel(
    wait_seconds: float,
    cancel_event: Optional[threading.Event],
    sleep_fn: Optional[Callable[[float], None]],
) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise LLMCancelledError()

    if sleep_fn is not None:
        sleep_fn(wait_seconds)
        if cancel_event is not None and cancel_event.is_set():
            raise LLMCancelledError()
        return

    if cancel_event is not None:
        cancelled = cancel_event.wait(timeout=wait_seconds)
        if cancelled:
            raise LLMCancelledError()
        return

    time.sleep(wait_seconds)


def run_with_transient_retry(
    fn: Callable[[], R],
    *,
    max_retries: int = 2,
    base_seconds: float = 2.0,
    label: str = "Gemini",
    cancel_event: Optional[threading.Event] = None,
    on_warning: Optional[Callable[[str], None]] = None,
    deadline_monotonic: Optional[float] = None,
    sleep_fn: Optional[Callable[[float], None]] = None,
) -> R:
    """Execute fn() with exponential backoff + jitter on transient errors only."""
    ctx = get_retry_context()
    eff_cancel = cancel_event if cancel_event is not None else ctx.cancel_event
    eff_warning = on_warning if on_warning is not None else ctx.on_warning
    eff_deadline = (
        deadline_monotonic if deadline_monotonic is not None else ctx.deadline_monotonic
    )
    eff_sleep = sleep_fn if sleep_fn is not None else ctx.sleep_fn

    attempts = max(0, max_retries) + 1
    last_exc: Optional[Exception] = None

    for attempt in range(attempts):
        if eff_cancel is not None and eff_cancel.is_set():
            raise LLMCancelledError()

        if eff_deadline is not None and time.monotonic() >= eff_deadline:
            raise LLMTimeoutError("Review timeout reached before starting LLM call.")

        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if eff_cancel is not None and eff_cancel.is_set():
                raise LLMCancelledError() from exc

            if not is_transient_error(exc) or attempt >= max_retries:
                raise

            hint = getattr(exc, "retry_after_seconds", None)
            if isinstance(hint, (int, float)) and hint > 0:
                wait_seconds = min(float(hint), MAX_SINGLE_RETRY_WAIT_SECONDS)
            else:
                jitter = random.uniform(0.0, 0.35)
                wait_seconds = min(
                    base_seconds * (2**attempt) + jitter,
                    MAX_SINGLE_RETRY_WAIT_SECONDS,
                )

            if eff_deadline is not None:
                remaining = eff_deadline - time.monotonic()
                if remaining <= 0.15:
                    raise LLMTimeoutError(
                        "Review timeout reached; stopping LLM retries."
                    ) from exc
                wait_seconds = min(wait_seconds, max(0.05, remaining - 0.1))

            status_code = getattr(exc, "status_code", None)
            if status_code == 504:
                reason = "timed out (504)"
            elif status_code in (429, 500, 503):
                reason = f"busy ({status_code})"
            else:
                reason = "temporarily unavailable"

            if eff_warning is not None:
                eff_warning(
                    f"{label} {reason}, retrying in {_format_wait_seconds(wait_seconds)} "
                    f"(attempt {attempt + 1} of {max_retries})"
                )

            if status_code in (429, 503) and ctx.on_rate_limit is not None:
                ctx.on_rate_limit(wait_seconds)

            if ctx.on_retry is not None:
                ctx.on_retry(attempt + 1)

            _sleep_or_cancel(wait_seconds, eff_cancel, eff_sleep)

    assert last_exc is not None
    raise last_exc
