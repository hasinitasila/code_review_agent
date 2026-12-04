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
