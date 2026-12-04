from dataclasses import dataclass, field
import threading
import time
from typing import Optional


@dataclass
class ReviewRunState:
    """Mutable shared state tracked across the orchestrator, specialists, and verifier."""

    start_time: float
    max_llm_calls: int
    agent_timeout_seconds: int
    review_timeout_seconds: int
    cancel_event: Optional[threading.Event] = None
    llm_calls_used: int = 0
    tools_called: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    llm_attempts: int = 0
    llm_successes: int = 0

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.start_time

    def is_cancelled(self) -> bool:
        return bool(self.cancel_event is not None and self.cancel_event.is_set())

    def budget_exhausted(self) -> bool:
        return self.llm_calls_used >= self.max_llm_calls

    def review_timed_out(self) -> bool:
        return self.elapsed_seconds() >= self.review_timeout_seconds

    def record_tool(self, tool_name: str) -> None:
        if tool_name not in self.tools_called:
            self.tools_called.append(tool_name)
