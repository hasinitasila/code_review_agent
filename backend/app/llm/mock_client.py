import time
from collections import Counter
from typing import TypeVar

from pydantic import BaseModel

from app.llm.base import LLMClient, LLMResponseError
from app.schemas import Finding, ReviewResult

T = TypeVar("T", bound=BaseModel)


class MockLLMClient(LLMClient):
    """Deterministic mock LLM client for offline demos and testing without an API key."""

    provider_name = "mock"
    model_name = "mock-reviewer-v1"

    def __init__(self, delay_seconds: float = 0.6) -> None:
        self._delay_seconds = delay_seconds

    def generate_text(self, system: str, prompt: str) -> str:
        time.sleep(self._delay_seconds)
        preview = " ".join(prompt.strip().split())[:80]
        return (
            f"[Mock Mode] Ready to review code. Received prompt: \"{preview}\""
        )

    def generate_json(self, system: str, prompt: str, schema: type[T]) -> T:
        time.sleep(self._delay_seconds)
        if schema is ReviewResult or issubclass(schema, ReviewResult):
            result = _build_canned_review_result()
            return schema.model_validate(result.model_dump())
        raise LLMResponseError(
            f"MockLLMClient does not have a canned fixture for schema {schema.__name__}."
        )


def _build_canned_review_result() -> ReviewResult:
    findings = [
        Finding(
            id="mock-sec-1",
            category="security",
            severity="high",
            title="Potential SQL injection via string formatting",
            description=(
                "User-controlled input appears to be interpolated directly into a SQL query string, "
                "which allows attackers to alter query logic."
            ),
            line_start=14,
            line_end=16,
            suggestion="Use parameterized queries or bound parameters instead of f-strings.",
            fixed_code='cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))',
            source="llm",
        ),
        Finding(
            id="mock-bug-1",
            category="bug",
            severity="medium",
            title="Missing None check before accessing response payload",
            description=(
                "Calling .get() on a value that may be None when an upstream lookup returns no match "
                "will raise an AttributeError at runtime."
            ),
            line_start=27,
            line_end=29,
            suggestion="Guard against None before reading attributes from the returned object.",
            fixed_code="if record is None:\n    return None\nreturn record.get('email')",
            source="llm",
        ),
        Finding(
            id="mock-perf-1",
            category="performance",
            severity="medium",
            title="Repeated linear membership check inside loop",
            description=(
                "Checking membership against a list inside a loop leads to O(n * m) time complexity "
                "as the collection grows."
            ),
            line_start=41,
            line_end=44,
            suggestion="Convert the lookup list to a set once before iterating.",
            fixed_code="allowed_ids = set(allowed_list)\nfiltered = [item for item in items if item.id in allowed_ids]",
            source="llm",
        ),
        Finding(
            id="mock-style-1",
            category="style",
            severity="low",
            title="Broad exception clause hides actionable failure context",
            description=(
                "Catching a bare Exception and returning a generic fallback makes debugging harder "
                "and can mask unexpected programming errors."
            ),
            line_start=58,
            line_end=61,
            suggestion="Catch specific expected exceptions and log or re-raise with context.",
            fixed_code="except ValueError as exc:\n    raise HTTPException(status_code=400, detail=str(exc)) from exc",
            source="llm",
        ),
    ]

    severity_counts = dict(Counter(item.severity for item in findings))
    category_counts = dict(Counter(item.category for item in findings))

    return ReviewResult(
        findings=findings,
        summary=(
            "Mock review completed: identified 4 sample issues across security, bugs, "
            "performance, and style."
        ),
        counts_by_severity=severity_counts,
        counts_by_category=category_counts,
    )
