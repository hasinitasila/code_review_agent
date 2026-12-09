from dataclasses import dataclass, field
from datetime import datetime, timezone
import threading
import time
from typing import Any, Callable, Optional, TypeVar

from pydantic import BaseModel

from app.agent.events import AgentEvent, make_event
from app.llm.base import LLMCancelledError, LLMClient
from app.llm.retry import retry_context, run_with_transient_retry

T = TypeVar("T", bound=BaseModel)


@dataclass
class ReviewRunState:
    """Thread-safe mutable shared state tracked across orchestrator, specialists, and verifier."""

    start_time: float
    max_llm_calls: int
    agent_timeout_seconds: int
    review_timeout_seconds: int
    llm_max_retries: int = 2
    llm_retry_base_seconds: float = 2.0
    max_concurrent_llm_calls: int = 2
    cancel_event: Optional[threading.Event] = None
    live_event_sink: Optional[Callable[[AgentEvent], None]] = None
    run_id: str = ""
    language: str = "python"
    llm_calls_used: int = 0
    tools_called: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failed_agents: list[str] = field(default_factory=list)
    llm_attempts: int = 0
    llm_successes: int = 0
    llm_call_records: list[dict[str, Any]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _llm_semaphore: threading.Semaphore = field(init=False, repr=False)
    _shared_backoff_until: float = field(default=0.0, init=False, repr=False)

    def __post_init__(self) -> None:
        limit = max(1, int(self.max_concurrent_llm_calls))
        self._llm_semaphore = threading.Semaphore(limit)

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.start_time

    def remaining_seconds(self) -> float:
        return max(0.0, self.review_timeout_seconds - self.elapsed_seconds())

    def deadline_monotonic(self) -> float:
        return self.start_time + self.review_timeout_seconds

    def is_cancelled(self) -> bool:
        return bool(self.cancel_event is not None and self.cancel_event.is_set())

    def budget_exhausted(self) -> bool:
        with self._lock:
            return self.llm_calls_used >= self.max_llm_calls

    def try_reserve_llm_call(self) -> bool:
        """Atomically reserve one logical LLM call slot before dispatching it."""
        with self._lock:
            if self.is_cancelled() or self.review_timed_out():
                return False
            if self.llm_calls_used >= self.max_llm_calls:
                return False
            self.llm_calls_used += 1
            self.llm_attempts += 1
            return True

    def record_llm_success(self) -> None:
        with self._lock:
            self.llm_successes += 1

    def review_timed_out(self) -> bool:
        return self.elapsed_seconds() >= self.review_timeout_seconds

    def record_tool(self, tool_name: str) -> None:
        with self._lock:
            if tool_name not in self.tools_called:
                self.tools_called.append(tool_name)

    def add_warning(self, message: str) -> None:
        with self._lock:
            self.warnings.append(message)

    def mark_agent_failed(self, agent_name: str) -> None:
        with self._lock:
            if agent_name not in self.failed_agents:
                self.failed_agents.append(agent_name)

    def notify_rate_limit(self, wait_seconds: float) -> None:
        with self._lock:
            deadline = time.monotonic() + max(0.0, float(wait_seconds))
            if deadline > self._shared_backoff_until:
                self._shared_backoff_until = deadline

    def wait_for_shared_backoff(self) -> None:
        with self._lock:
            remaining = self._shared_backoff_until - time.monotonic()
        if remaining <= 0:
            return
        remaining = min(remaining, self.remaining_seconds())
        if remaining <= 0:
            return
        if self.cancel_event is not None:
            if self.cancel_event.wait(timeout=remaining):
                raise LLMCancelledError()
        else:
            time.sleep(remaining)

    def make_warning_callback(
        self,
        agent: str,
        buffered_events: list[AgentEvent],
    ) -> Callable[[str], None]:
        """Return a callback that emits warning events live when streaming or buffers them."""

        def _emit(message: str) -> None:
            self.add_warning(message)
            evt = make_event("warning", agent, message)
            if self.live_event_sink is not None:
                self.live_event_sink(evt)
            else:
                buffered_events.append(evt)

        return _emit

    def call_llm_json(
        self,
        *,
        agent: str,
        llm_client: LLMClient,
        system: str,
        prompt: str,
        schema: type[T],
        buffered_events: list[AgentEvent],
    ) -> T:
        """Invoke llm_client.generate_json with semaphore, shared backoff, and retry context."""
        warning_cb = self.make_warning_callback(agent, buffered_events)
        t0 = time.monotonic()
        input_tokens: Optional[int] = None
        output_tokens: Optional[int] = None
        retry_count = 0
        success = True
        error_type: Optional[str] = None

        def _on_usage(inp: Optional[int], out: Optional[int]) -> None:
            nonlocal input_tokens, output_tokens
            if inp is not None:
                input_tokens = (input_tokens or 0) + int(inp)
            if out is not None:
                output_tokens = (output_tokens or 0) + int(out)

        def _on_retry(attempt_num: int) -> None:
            nonlocal retry_count
            if attempt_num > retry_count:
                retry_count = attempt_num

        agent_role = agent if agent in ("planner", "verifier") else "specialist"
        category = agent.removesuffix("_specialist") if agent_role == "specialist" else None

        try:
            self.wait_for_shared_backoff()
            with self._llm_semaphore:
                if self.is_cancelled():
                    raise LLMCancelledError()
                with retry_context(
                    cancel_event=self.cancel_event,
                    on_warning=warning_cb,
                    on_rate_limit=self.notify_rate_limit,
                    on_usage=_on_usage,
                    on_retry=_on_retry,
                    deadline_monotonic=self.deadline_monotonic(),
                ):
                    if getattr(llm_client, "handles_retries", False):
                        return llm_client.generate_json(system, prompt, schema)
                    return run_with_transient_retry(
                        lambda: llm_client.generate_json(system, prompt, schema),
                        max_retries=self.llm_max_retries,
                        base_seconds=self.llm_retry_base_seconds,
                        label=llm_client.provider_name.capitalize(),
                    )
        except Exception as exc:
            success = False
            error_type = type(exc).__name__
            raise
        finally:
            latency_ms = int((time.monotonic() - t0) * 1000)
            record = {
                "run_id": self.run_id,
                "agent": agent_role,
                "category": category,
                "model": getattr(llm_client, "model_name", "unknown"),
                "language": self.language,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "latency_ms": latency_ms,
                "success": success,
                "error_type": error_type,
                "retry_count": retry_count,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            with self._lock:
                self.llm_call_records.append(record)
