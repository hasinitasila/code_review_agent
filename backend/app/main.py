from fastapi import Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.agent import run_review_with_trace
from app.config import get_settings
from app.llm import LLMError, get_llm_client
from app.schemas import (
    ConfigStatusResponse,
    Finding,
    LLMTestRequest,
    LLMTestResponse,
    ReviewApiResponse,
    ReviewRequest,
    ToolsAnalyzeResponse,
)
from app.tools import (
    chunk_code,
    get_code_metrics,
    parse_code_or_diff,
    run_bandit,
    run_ruff,
)

settings = get_settings()

app = FastAPI(title=settings.app_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}


@app.get("/config/status", response_model=ConfigStatusResponse)
def config_status() -> ConfigStatusResponse:
    """Return safe runtime LLM configuration status without exposing any secrets."""
    cfg = get_settings()
    return ConfigStatusResponse(
        provider=cfg.effective_provider,
        model="mock-reviewer-v1" if cfg.mock_mode else cfg.gemini_model,
        mock_mode=cfg.mock_mode,
        key_configured=cfg.key_configured,
    )


@app.post("/llm/test", response_model=LLMTestResponse)
def test_llm(payload: LLMTestRequest | None = Body(default=None)) -> LLMTestResponse:
    """Send a tiny test prompt through the active LLM client."""
    cfg = get_settings()
    request_data = payload or LLMTestRequest()
    try:
        client = get_llm_client(cfg)
        reply = client.generate_text(
            system="You are a helpful code review assistant.",
            prompt=request_data.prompt,
        )
    except LLMError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return LLMTestResponse(
        ok=True,
        provider=client.provider_name,
        model=client.model_name,
        mock_mode=cfg.mock_mode,
        reply=reply,
    )


def _deduplicate_syntax_findings(findings: list[Finding]) -> list[Finding]:
    seen_syntax: set[tuple[int | None, str]] = set()
    deduped: list[Finding] = []
    for item in findings:
        if item.title.startswith("SyntaxError:"):
            key = (item.line_start, item.title)
            if key in seen_syntax:
                continue
            seen_syntax.add(key)
        deduped.append(item)
    return deduped


@app.post("/tools/analyze", response_model=ToolsAnalyzeResponse)
def analyze_with_tools(request: ReviewRequest) -> ToolsAnalyzeResponse:
    """Run deterministic static tools (ruff, bandit, chunker, metrics) with no LLM calls."""
    if request.mode == "diff":
        parsed = parse_code_or_diff(
            request.code,
            mode="diff",
            filename=request.filename,
        )
        rebuilt_files = parsed.get("rebuilt_files", [])
        findings: list[Finding] = []
        total_chunks = 0
        combined_code_parts: list[str] = []

        for file_data in rebuilt_files:
            file_code = file_data.get("code", "")
            file_name = file_data.get("filename") or request.filename or "snippet.py"
            if not file_code.strip():
                continue
            combined_code_parts.append(file_code)
            findings.extend(
                run_ruff(file_code, filename=file_name, language=request.language)
            )
            findings.extend(
                run_bandit(file_code, filename=file_name, language=request.language)
            )
            total_chunks += len(
                chunk_code(file_code, language=request.language or "python")
            )

        combined_code = "\n".join(combined_code_parts)
        metrics = get_code_metrics(
            combined_code,
            language=request.language or "python",
        )
        return ToolsAnalyzeResponse(
            findings=_deduplicate_syntax_findings(findings),
            metrics=metrics,
            chunks_count=total_chunks,
        )

    filename = request.filename or "snippet.py"
    findings = run_ruff(request.code, filename=filename, language=request.language)
    findings.extend(
        run_bandit(request.code, filename=filename, language=request.language)
    )
    chunks = chunk_code(request.code, language=request.language or "python")
    metrics = get_code_metrics(request.code, language=request.language or "python")

    return ToolsAnalyzeResponse(
        findings=_deduplicate_syntax_findings(findings),
        metrics=metrics,
        chunks_count=len(chunks),
    )


@app.post("/review", response_model=ReviewApiResponse)
def review_code(request: ReviewRequest) -> ReviewApiResponse:
    """Run the full multi-agent code review pipeline and return result plus event trace."""
    cfg = get_settings()
    try:
        result, trace = run_review_with_trace(request, settings=cfg)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ReviewApiResponse(**result.model_dump(), trace=trace)
