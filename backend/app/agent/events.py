from datetime import datetime, timezone
from typing import Any, Literal, Optional
from uuid import uuid4

from pydantic import BaseModel

EventType = Literal[
    "started",
    "plan",
    "agent_start",
    "tool_call",
    "tool_result",
    "thinking",
    "finding",
    "verify",
    "agent_done",
    "warning",
    "done",
    "error",
]


class AgentEvent(BaseModel):
    """Structured trace event emitted during the agentic code review pipeline."""

    id: str
    timestamp: str
    type: EventType
    agent: str
    message: str
    data: Optional[dict[str, Any]] = None
    duration_ms: Optional[int] = None


def truncate_thinking(text: str, max_len: int = 220) -> str:
    """Truncate a reasoning summary on a word boundary and append '...' if shortened."""
    stripped = text.strip()
    if not stripped:
        return ""
    first_line = " ".join(stripped.splitlines()[0].split())
    if len(first_line) <= max_len:
        return first_line
    cut = first_line[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not cut:
        cut = first_line[:max_len]
    return f"{cut}..."


def make_event(
    event_type: EventType,
    agent: str,
    message: str,
    data: Optional[dict[str, Any]] = None,
    duration_ms: Optional[int] = None,
) -> AgentEvent:
    """Create a timestamped AgentEvent."""
    return AgentEvent(
        id=uuid4().hex[:12],
        timestamp=datetime.now(timezone.utc).isoformat(),
        type=event_type,
        agent=agent,
        message=message,
        data=data,
        duration_ms=duration_ms,
    )
