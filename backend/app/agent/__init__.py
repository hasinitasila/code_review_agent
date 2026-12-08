from importlib import import_module
from typing import Any

__all__ = [
    "AgentEvent",
    "EventType",
    "make_event",
    "run_review",
    "run_review_sync",
    "run_review_with_trace",
]

_EXPORT_MAP = {
    "AgentEvent": ("app.agent.events", "AgentEvent"),
    "EventType": ("app.agent.events", "EventType"),
    "make_event": ("app.agent.events", "make_event"),
    "run_review": ("app.agent.orchestrator", "run_review"),
    "run_review_sync": ("app.agent.orchestrator", "run_review_sync"),
    "run_review_with_trace": ("app.agent.orchestrator", "run_review_with_trace"),
}


def __getattr__(name: str) -> Any:
    if name not in _EXPORT_MAP:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = _EXPORT_MAP[name]
    mod = import_module(module_name)
    return getattr(mod, attr_name)
