from dataclasses import dataclass, field
import threading
import time
from typing import Callable, Optional, TypeVar

from pydantic import BaseModel

from app.agent.events import AgentEvent, make_event
from app.llm.base import LLMClient
from app.llm.retry import retry_context, run_with_transient_retry

T = TypeVar("T", bound=BaseModel)


@dataclass
class ReviewRunState:
    """Mutable shared state tracked across the orchestrator, specialists, and verifier."""

    start_time: float
    max_llm_calls: int
    agent_timeout_seconds: int
    review_timeout_seconds: int
    llm_max_retries: int = 2
    llm_retry_base_seconds: float = 2.0
    cancel_event: Optional[threading.Event] = None
    live_event_sink: Optional[Callable[[AgentEvent], None]] = None
    llm_calls_used: int = 0
    tools_called: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failed_agents: list[str] = field(default_factory=list)
    llm_attempts: int = 0
    llm_successes: int = 0

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.start_time

    def remaining_seconds(self) -> float:
        return max(0.0, self.review_timeout_seconds - self.elapsed_seconds())

    def deadline_monotonic(self) -> float:
        return self.start_time + self.review_timeout_seconds

    def is_cancelled(self) -> bool:
        return bool(self.cancel_event is not None and self.cancel_event.is_set())

    def budget_exhausted(self) -> bool:
        return self.llm_calls_used >= self.max_llm_calls

    def review_timed_out(self) -> bool:
        return self.elapsed_seconds() >= self.review_timeout_seconds

    def record_tool(self, tool_name: str) -> None:
        if tool_name not in self.tools_called:
            self.tools_called.append(tool_name)

    def mark_agent_failed(self, agent_name: str) -> None:
        if agent_name not in self.failed_agents:
            self.failed_agents.append(agent_name)

    def make_warning_callback(
        self,
        agent: str,
        buffered_events: list[AgentEvent],
    ) -> Callable[[str], None]:
        """Return a callback that emits warning events live when streaming or buffers them."""

        def _emit(message: str) -> None:
            self.warnings.append(message)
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
        """Invoke llm_client.generate_json with active retry context and fallback handling."""
        warning_cb = self.make_warning_callback(agent, buffered_events)
        with retry_context(
            cancel_event=self.cancel_event,
            on_warning=warning_cb,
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
