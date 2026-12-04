from typing import Literal, Optional

from pydantic import BaseModel, Field

Category = Literal["bug", "security", "performance", "style"]
Severity = Literal["critical", "high", "medium", "low", "info"]
FindingSource = Literal["llm", "ruff", "bandit"]
ReviewMode = Literal["code", "diff"]


class ReviewRequest(BaseModel):
    """Input payload for a code or diff review."""

    code: str = Field(..., min_length=1)
    filename: Optional[str] = None
    language: Optional[str] = None
    mode: ReviewMode = "code"


class Finding(BaseModel):
    """A single structured code review finding."""

    id: str
    category: Category
    severity: Severity
    title: str
    description: str
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    suggestion: str
    fixed_code: Optional[str] = None
    source: FindingSource = "llm"


class ReviewResult(BaseModel):
    """Aggregated review output containing findings, summary, and counts."""

    findings: list[Finding] = Field(default_factory=list)
    summary: str
    counts_by_severity: dict[str, int] = Field(default_factory=dict)
    counts_by_category: dict[str, int] = Field(default_factory=dict)


class ConfigStatusResponse(BaseModel):
    """Safe runtime configuration summary (never exposes API keys)."""

    provider: Literal["gemini", "mock"]
    model: str
    mock_mode: bool
    key_configured: bool


class LLMTestRequest(BaseModel):
    """Optional prompt payload for testing the active LLM client."""

    prompt: str = (
        "Reply in one short sentence confirming you are ready to review code."
    )


class LLMTestResponse(BaseModel):
    """Response from the /llm/test connectivity check."""

    ok: bool
    provider: Literal["gemini", "mock"]
    model: str
    mock_mode: bool
    reply: str


class ToolsAnalyzeResponse(BaseModel):
    """Static-analysis-only response from /tools/analyze."""

    findings: list[Finding] = Field(default_factory=list)
    metrics: dict[str, object] = Field(default_factory=dict)
    chunks_count: int
