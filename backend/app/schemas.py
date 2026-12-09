from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.agent.events import AgentEvent

Category = Literal["bug", "security", "performance", "style"]
Severity = Literal["critical", "high", "medium", "low", "info"]
Confidence = Literal["high", "medium", "low"]
Verdict = Literal["confirmed", "likely", "uncertain"]
FindingTag = Literal[
    "auth",
    "authz",
    "sql",
    "input-validation",
    "error-handling",
    "concurrency",
    "resource-leak",
    "deps-config",
    "maintainability",
    "api-design",
]
FindingSource = Literal[
    "llm",
    "ruff",
    "bandit",
    "eslint",
    "semgrep",
    "ruff+bandit",
    "ruff+llm",
    "bandit+llm",
    "ruff+bandit+llm",
    "eslint+llm",
    "semgrep+llm",
    "eslint+semgrep",
    "eslint+semgrep+llm",
]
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
    evidence: Optional[str] = None
    confidence: Optional[Confidence] = None
    impact: Optional[str] = None
    verdict: Optional[Verdict] = None
    fix_validated: Optional[bool] = None
    tags: list[FindingTag] = Field(default_factory=list)


class ReviewCoverage(BaseModel):
    """Chunk and character coverage metadata for a review run."""

    chunks_total: int
    chunks_reviewed: int
    chars_total: int
    chars_reviewed: int
    truncated: bool = False


class ReviewResult(BaseModel):
    """Aggregated review output containing findings, summary, counts, and budget metadata."""

    findings: list[Finding] = Field(default_factory=list)
    uncertain_findings: list[Finding] = Field(default_factory=list)
    summary: str
    counts_by_severity: dict[str, int] = Field(default_factory=dict)
    counts_by_category: dict[str, int] = Field(default_factory=dict)
    llm_calls_used: int = 0
    tools_called: list[str] = Field(default_factory=list)
    duration_ms: int = 0
    warnings: list[str] = Field(default_factory=list)
    degraded: bool = False
    failed_agents: list[str] = Field(default_factory=list)
    run_id: Optional[str] = None
    coverage: Optional[ReviewCoverage] = None


class ConfigStatusResponse(BaseModel):
    """Safe runtime configuration summary (never exposes API keys)."""

    provider: Literal["gemini", "mock"]
    model: str
    mock_mode: bool
    key_configured: bool
    max_code_chars: int = 20000
    max_files_per_batch: int = 10
    max_zip_bytes: int = 2000000
    max_llm_calls_per_batch: int = 40
    github_fetch_enabled: bool = True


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
    metrics: dict[str, Any] = Field(default_factory=dict)
    chunks_count: int


class ReviewApiResponse(ReviewResult):
    """Non-streaming /review response containing final ReviewResult fields plus trace events."""

    trace: list[AgentEvent] = Field(default_factory=list)


class SampleSummary(BaseModel):
    """Metadata describing a demo sample in backend/samples/."""

    id: str
    display_name: str
    filename: str
    language: str
    mode: ReviewMode
    description: str


class SampleDetail(SampleSummary):
    """Demo sample metadata together with its source content."""

    content: str


class HistorySettings(BaseModel):
    """User privacy preferences for persisted review history."""

    store_code: bool = True


class ReviewSummaryRecord(BaseModel):
    """Lightweight review history entry returned by GET /reviews."""

    id: str
    created_at: str
    filename: str
    language: str
    mode: str
    code_hash: str
    stored_code: bool
    degraded: bool
    duration_ms: int
    model: str
    provider: str
    finding_count: int
    counts_by_severity: dict[str, int] = Field(default_factory=dict)


class ReviewListResponse(BaseModel):
    """Paginated list of saved review summaries."""

    total: int
    limit: int
    offset: int
    items: list[ReviewSummaryRecord] = Field(default_factory=list)


class ReviewDetailRecord(ReviewSummaryRecord):
    """Full saved review record including result, optional trace, and optional code."""

    code: Optional[str] = None
    result: ReviewResult
    trace: Optional[list[AgentEvent]] = None


class DeleteReviewResponse(BaseModel):
    """Response after deleting one or more saved reviews."""

    deleted: int


class ExtractedFileItem(BaseModel):
    """A single file extracted from a Zip archive or fetched from GitHub."""

    path: str
    language: str
    mode: ReviewMode = "code"
    size: int
    content: str


class SkippedFileItem(BaseModel):
    """A file skipped during extraction, fetch, or batch estimation."""

    path: str
    reason: str


class ExtractZipResponse(BaseModel):
    """Response from POST /files/extract-zip."""

    files: list[ExtractedFileItem] = Field(default_factory=list)
    skipped: list[SkippedFileItem] = Field(default_factory=list)
    totals: dict[str, int] = Field(default_factory=dict)


class GitHubFetchRequest(BaseModel):
    """Request body for POST /files/fetch-github."""

    url: str = Field(..., min_length=1)


class GitHubFetchResponse(BaseModel):
    """Response from POST /files/fetch-github."""

    files: list[ExtractedFileItem] = Field(default_factory=list)
    skipped: list[SkippedFileItem] = Field(default_factory=list)


class BatchFileInput(BaseModel):
    """Input file item for batch estimate or batch stream."""

    path: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    language: Optional[str] = None
    mode: Optional[ReviewMode] = None


class BatchReviewRequest(BaseModel):
    """Request payload for POST /review/batch/estimate and /review/batch/stream."""

    files: list[BatchFileInput] = Field(..., min_length=1)


class BatchEstimateResponse(BaseModel):
    """Server-validated cost and limit estimate for a batch review."""

    file_count: int
    total_chars: int
    estimated_calls_per_file: list[dict[str, Any]] = Field(default_factory=list)
    total_estimated_llm_calls: int
    max_llm_calls_per_batch: int
    estimated_seconds: float
    skipped: list[SkippedFileItem] = Field(default_factory=list)
    valid: bool = True


class BatchReportFileResult(BaseModel):
    """Single file result item passed to POST /reports/batch."""

    path: str
    result: ReviewResult


class BatchReportRequest(BaseModel):
    """Request payload for POST /reports/batch."""

    format: Literal["md", "sarif", "json"]
    results: list[BatchReportFileResult] = Field(default_factory=list)


class LLMCallMetricRecord(BaseModel):
    """Persisted per-LLM-call telemetry row (no prompts, code, or keys)."""

    id: int
    run_id: str
    agent: str
    category: Optional[str] = None
    model: str
    language: str
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    latency_ms: int
    success: bool
    error_type: Optional[str] = None
    retry_count: int = 0
    created_at: str


class ReviewRunMetricRecord(BaseModel):
    """Persisted review-run telemetry summary."""

    run_id: str
    started_at: str
    filename: str
    language: str
    mode: str
    model: str
    status: str
    degraded: bool
    duration_ms: int
    llm_calls: int
    chunks_total: int
    chunks_reviewed: int
    findings_candidates: int
    findings_retained: int
    findings_merged: int
    findings_rejected: int
    est_cost: Optional[float] = None


class MetricsRunListResponse(BaseModel):
    """Paginated list of review run metrics."""

    total: int
    limit: int
    offset: int
    items: list[ReviewRunMetricRecord] = Field(default_factory=list)


class MetricsRunDetailResponse(BaseModel):
    """Single review run metric together with its LLM call rows."""

    run: ReviewRunMetricRecord
    calls: list[LLMCallMetricRecord] = Field(default_factory=list)


class StatsSummaryResponse(BaseModel):
    """Aggregate review and LLM telemetry summary."""

    total_runs: int
    findings_by_severity: dict[str, int] = Field(default_factory=dict)
    findings_by_category: dict[str, int] = Field(default_factory=dict)
    avg_duration_ms: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    failure_rate: float = 0.0
    retry_rate: float = 0.0
    avg_latency_ms_by_agent: dict[str, float] = Field(default_factory=dict)
