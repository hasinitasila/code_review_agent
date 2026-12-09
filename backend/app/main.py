import asyncio
import contextlib
import json
import logging
import threading
import time
from typing import Any, AsyncIterator

from fastapi import Body, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.agent import AgentEvent, make_event, run_review, run_review_with_trace
from app.config import Settings, get_settings
from app.context import build_project_context
from app.files.github_fetch import GitHubFetchError, fetch_github
from app.files.zip_extract import ZipValidationError, extract_zip, sanitize_display_path
from app.llm import LLMError, get_llm_client
from app.reports import combine_results, to_markdown_batch, to_sarif_batch
from app.review_guard import ReviewBusyError, review_guard
from app.samples_catalog import get_sample, list_samples
from app.schemas import (
    BatchEstimateResponse,
    BatchReportRequest,
    BatchReviewRequest,
    ConfigStatusResponse,
    DeleteReviewResponse,
    ExtractZipResponse,
    Finding,
    GitHubFetchRequest,
    GitHubFetchResponse,
    HistorySettings,
    LLMTestRequest,
    LLMTestResponse,
    MetricsRunDetailResponse,
    MetricsRunListResponse,
    ReviewApiResponse,
    ReviewDetailRecord,
    ReviewListResponse,
    ReviewRequest,
    ReviewResult,
    SampleDetail,
    SampleSummary,
    SkippedFileItem,
    StatsSummaryResponse,
    ToolsAnalyzeResponse,
)
from app.storage import (
    delete_all_reviews,
    delete_review,
    get_history_settings,
    get_metric_run,
    get_review,
    get_stats_summary,
    list_metric_runs,
    list_reviews,
    save_review,
    update_history_settings,
)
from app.tools import (
    chunk_code,
    get_code_metrics,
    parse_code_or_diff,
    run_bandit,
    run_ruff,
)

logger = logging.getLogger(__name__)

HEARTBEAT_INTERVAL_SECONDS = 10.0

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
        max_code_chars=cfg.max_code_chars,
        max_files_per_batch=cfg.max_files_per_batch,
        max_zip_bytes=cfg.max_zip_bytes,
        max_llm_calls_per_batch=cfg.max_llm_calls_per_batch,
        github_fetch_enabled=cfg.github_fetch_enabled,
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


def _validate_review_request(request: ReviewRequest, cfg: Settings) -> None:
    if not request.code.strip():
        raise HTTPException(status_code=400, detail="Code input cannot be empty.")
    if len(request.code) > cfg.max_code_chars:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Input exceeds MAX_CODE_CHARS limit "
                f"({len(request.code)} > {cfg.max_code_chars} characters)."
            ),
        )


def _format_sse(event_name: str, payload_json: str) -> str:
    return f"event: {event_name}\ndata: {payload_json}\n\n"


@app.post("/review", response_model=ReviewApiResponse)
def review_code(request: ReviewRequest) -> ReviewApiResponse:
    """Run the full multi-agent code review pipeline and return result plus event trace."""
    cfg = get_settings()
    _validate_review_request(request, cfg)

    try:
        review_guard.acquire(cfg.review_cooldown_seconds)
    except ReviewBusyError as exc:
        raise HTTPException(status_code=429, detail=exc.message) from exc

    try:
        result, trace = run_review_with_trace(request, settings=cfg)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        review_guard.release()

    try:
        save_review(
            request=request,
            result=result,
            trace=trace,
            model="mock-reviewer-v1" if cfg.mock_mode else cfg.gemini_model,
            provider=cfg.effective_provider,
        )
    except Exception as exc:
        logger.warning("Failed to save review history: %s", exc)

    return ReviewApiResponse(**result.model_dump(), trace=trace)


@app.post("/review/stream")
async def review_code_stream(
    request: ReviewRequest,
    raw_request: Request,
) -> StreamingResponse:
    """Stream live AgentEvent updates over Server-Sent Events followed by the final 'result' event."""
    cfg = get_settings()
    _validate_review_request(request, cfg)

    try:
        review_guard.acquire(cfg.review_cooldown_seconds)
    except ReviewBusyError as exc:
        raise HTTPException(status_code=429, detail=exc.message) from exc

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    cancel_event = threading.Event()

    def _safe_enqueue(item: tuple[str, Any]) -> None:
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(queue.put_nowait, item)

    def _worker() -> None:
        try:
            for event in run_review(
                request,
                settings=cfg,
                cancel_event=cancel_event,
                live_event_sink=lambda evt: _safe_enqueue(("event", evt)),
            ):
                if cancel_event.is_set():
                    break
                _safe_enqueue(("event", event))
        except Exception as exc:
            _safe_enqueue(("error", f"Review pipeline failed: {exc}"))
        finally:
            review_guard.release()
            _safe_enqueue(("eof", None))

    try:
        worker_thread = threading.Thread(target=_worker, daemon=True)
        worker_thread.start()
    except Exception:
        review_guard.release()
        raise

    async def event_generator() -> AsyncIterator[str]:
        collected_trace: list[AgentEvent] = []
        try:
            while True:
                if await raw_request.is_disconnected():
                    cancel_event.set()
                    break

                try:
                    kind, payload = await asyncio.wait_for(
                        queue.get(),
                        timeout=HEARTBEAT_INTERVAL_SECONDS,
                    )
                except asyncio.TimeoutError:
                    if await raw_request.is_disconnected():
                        cancel_event.set()
                        break
                    yield ": ping\n\n"
                    continue

                if kind == "eof":
                    break

                if kind == "error":
                    err_evt: AgentEvent = make_event("error", "orchestrator", str(payload))
                    yield _format_sse("error", err_evt.model_dump_json())
                    break

                evt: AgentEvent = payload
                collected_trace.append(evt)
                yield _format_sse(evt.type, evt.model_dump_json())

                if evt.type == "done" and evt.data is not None:
                    try:
                        save_review(
                            request=request,
                            result=evt.data,
                            trace=collected_trace,
                            model="mock-reviewer-v1" if cfg.mock_mode else cfg.gemini_model,
                            provider=cfg.effective_provider,
                        )
                    except Exception as exc:
                        logger.warning("Failed to save streamed review history: %s", exc)
                        warn_evt = make_event(
                            "warning",
                            "storage",
                            "Could not save review history",
                        )
                        yield _format_sse("warning", warn_evt.model_dump_json())
                    yield _format_sse("result", json.dumps(evt.data))
        finally:
            cancel_event.set()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/samples", response_model=list[SampleSummary])
def get_samples() -> list[SampleSummary]:
    """List available demo code/diff samples."""
    return list_samples()


@app.get("/samples/{sample_id:path}", response_model=SampleDetail)
def get_sample_by_id(sample_id: str) -> SampleDetail:
    """Return metadata and content for a single demo sample."""
    try:
        return get_sample(sample_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/reviews", response_model=ReviewListResponse)
def get_reviews(
    limit: int = 20,
    offset: int = 0,
    q: str | None = None,
    degraded: bool | None = None,
    language: str | None = None,
    since: str | None = None,
) -> ReviewListResponse:
    """List saved reviews (newest first, paginated, without large result/trace payloads)."""
    return list_reviews(
        limit=limit,
        offset=offset,
        q=q,
        degraded=degraded,
        language=language,
        since=since,
    )


@app.get("/reviews/{review_id}", response_model=ReviewDetailRecord)
def get_review_by_id(review_id: str) -> ReviewDetailRecord:
    """Return full saved review record by UUID."""
    try:
        record = get_review(review_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Review not found.")
    return record


@app.delete("/reviews/{review_id}", response_model=DeleteReviewResponse)
def delete_review_by_id(review_id: str) -> DeleteReviewResponse:
    """Delete a single saved review by UUID."""
    try:
        deleted = delete_review(review_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Review not found.")
    return DeleteReviewResponse(deleted=1)


@app.delete("/reviews", response_model=DeleteReviewResponse)
def clear_reviews(confirm: bool = Query(default=False)) -> DeleteReviewResponse:
    """Delete all saved reviews (requires confirm=true)."""
    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Query parameter confirm=true is required to delete all reviews.",
        )
    return delete_all_reviews()


@app.get("/settings/history", response_model=HistorySettings)
def read_history_settings() -> HistorySettings:
    """Return current review history privacy settings."""
    return get_history_settings()


@app.put("/settings/history", response_model=HistorySettings)
def save_history_settings(payload: HistorySettings) -> HistorySettings:
    """Update review history privacy settings."""
    return update_history_settings(payload.store_code)


@app.get("/metrics/runs", response_model=MetricsRunListResponse)
def get_metrics_runs(limit: int = 20, offset: int = 0) -> MetricsRunListResponse:
    """List persisted review run metrics (newest first, paginated)."""
    return list_metric_runs(limit=limit, offset=offset)


@app.get("/metrics/runs/{run_id}", response_model=MetricsRunDetailResponse)
def get_metrics_run_detail(run_id: str) -> MetricsRunDetailResponse:
    """Return a single review run's metrics and per-call LLM telemetry."""
    try:
        detail = get_metric_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if detail is None:
        raise HTTPException(status_code=404, detail="Run metrics not found.")
    return detail


@app.get("/stats/summary", response_model=StatsSummaryResponse)
def read_stats_summary() -> StatsSummaryResponse:
    """Return aggregate review and LLM telemetry summary."""
    return get_stats_summary()


@app.post("/files/extract-zip", response_model=ExtractZipResponse)
async def extract_zip_endpoint(request: Request) -> ExtractZipResponse:
    """Extract reviewable code/diff files in memory from a raw Zip request body."""
    cfg = get_settings()
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > cfg.max_zip_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Zip archive exceeds {cfg.max_zip_bytes} byte limit.",
                )
        except ValueError:
            pass

    raw_body = await request.body()
    if len(raw_body) > cfg.max_zip_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Zip archive exceeds {cfg.max_zip_bytes} byte limit.",
        )

    try:
        files, skipped, totals = extract_zip(
            raw_body,
            max_zip_bytes=cfg.max_zip_bytes,
            max_zip_entries=cfg.max_zip_entries,
            max_uncompressed_total_bytes=cfg.max_uncompressed_total_bytes,
            max_compression_ratio=cfg.max_compression_ratio,
            max_files_per_batch=cfg.max_files_per_batch,
            max_code_chars=cfg.max_code_chars,
        )
    except ZipValidationError as exc:
        status = 413 if "exceeds" in str(exc).lower() else 400
        raise HTTPException(status_code=status, detail=str(exc)) from exc

    return ExtractZipResponse(files=files, skipped=skipped, totals=totals)


@app.post("/files/fetch-github", response_model=GitHubFetchResponse)
def fetch_github_endpoint(payload: GitHubFetchRequest) -> GitHubFetchResponse:
    """Fetch a public GitHub file or PR diff with SSRF and size protections."""
    cfg = get_settings()
    try:
        files, skipped = fetch_github(payload.url, cfg)
    except GitHubFetchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return GitHubFetchResponse(files=files, skipped=skipped)


def _plan_batch_files(
    payload: BatchReviewRequest,
    cfg: Settings,
) -> tuple[list[dict[str, Any]], list[SkippedFileItem]]:
    accepted: list[dict[str, Any]] = []
    skipped: list[SkippedFileItem] = []

    for item in payload.files:
        safe_path = sanitize_display_path(item.path) or "snippet.py"
        if not item.content.strip():
            skipped.append(SkippedFileItem(path=safe_path, reason="Empty content"))
            continue
        if len(item.content) > cfg.max_code_chars:
            skipped.append(
                SkippedFileItem(
                    path=safe_path,
                    reason=f"Exceeds {cfg.max_code_chars} character limit",
                )
            )
            continue
        if len(accepted) >= cfg.max_files_per_batch:
            skipped.append(
                SkippedFileItem(
                    path=safe_path,
                    reason=f"Batch file limit ({cfg.max_files_per_batch}) reached",
                )
            )
            continue
        accepted.append(
            {
                "path": safe_path,
                "content": item.content,
                "language": item.language,
                "mode": item.mode or ("diff" if safe_path.endswith((".patch", ".diff")) else "code"),
            }
        )
    return accepted, skipped


@app.post("/review/batch/estimate", response_model=BatchEstimateResponse)
def estimate_batch_review(payload: BatchReviewRequest) -> BatchEstimateResponse:
    """Validate batch files against server limits and estimate LLM calls/time."""
    cfg = get_settings()
    accepted, skipped = _plan_batch_files(payload, cfg)

    per_file_est: list[dict[str, Any]] = []
    total_chars = 0
    raw_calls = 0

    for item in accepted:
        chars = len(item["content"])
        total_chars += chars
        est_calls = min(cfg.max_llm_calls_per_review, 6)
        raw_calls += est_calls
        per_file_est.append({"path": item["path"], "estimated_calls": est_calls, "chars": chars})

    capped_calls = min(cfg.max_llm_calls_per_batch, raw_calls)
    cooldown_total = max(0, len(accepted) - 1) * cfg.batch_file_cooldown_seconds
    est_seconds = round(len(accepted) * (1.5 if cfg.mock_mode else 6.0) + cooldown_total, 1)

    return BatchEstimateResponse(
        file_count=len(accepted),
        total_chars=total_chars,
        estimated_calls_per_file=per_file_est,
        total_estimated_llm_calls=capped_calls,
        max_llm_calls_per_batch=cfg.max_llm_calls_per_batch,
        estimated_seconds=est_seconds,
        skipped=skipped,
        valid=len(accepted) > 0,
    )


@app.post("/review/batch/stream")
async def review_batch_stream(
    payload: BatchReviewRequest,
    raw_request: Request,
) -> StreamingResponse:
    """Stream sequential multi-file code reviews over SSE under one ReviewGuard lock."""
    cfg = get_settings()
    accepted, pre_skipped = _plan_batch_files(payload, cfg)
    if not accepted:
        raise HTTPException(
            status_code=400,
            detail="No valid files remain after applying batch size and count limits.",
        )

    try:
        review_guard.acquire(cfg.review_cooldown_seconds)
    except ReviewBusyError as exc:
        raise HTTPException(status_code=429, detail=exc.message) from exc

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    cancel_event = threading.Event()

    def _safe_enqueue(event_name: str, data_dict: dict[str, Any]) -> None:
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(queue.put_nowait, (event_name, data_dict))

    def _worker() -> None:
        batch_start = time.monotonic()
        batch_calls_used = 0
        file_results: list[dict[str, Any]] = []
        failed_files: list[dict[str, str]] = []
        skipped_files: list[dict[str, str]] = [s.model_dump() for s in pre_skipped]
        degraded_files: list[str] = []
        model_name = "mock-reviewer-v1" if cfg.mock_mode else cfg.gemini_model
        provider_name = cfg.effective_provider

        try:
            _safe_enqueue(
                "batch_started",
                {
                    "files": [f["path"] for f in accepted],
                    "limits": {
                        "max_files_per_batch": cfg.max_files_per_batch,
                        "max_llm_calls_per_batch": cfg.max_llm_calls_per_batch,
                        "batch_timeout_seconds": cfg.batch_timeout_seconds,
                    },
                    "pre_skipped": skipped_files,
                },
            )
            project_ctx = build_project_context(
                accepted,
                context_max_chars=cfg.context_max_chars,
            )

            for idx, file_item in enumerate(accepted):
                if cancel_event.is_set():
                    break

                elapsed = time.monotonic() - batch_start
                if elapsed >= cfg.batch_timeout_seconds:
                    for rem in accepted[idx:]:
                        skipped_files.append(
                            {"path": rem["path"], "reason": "skipped (batch timeout reached)"}
                        )
                    break

                remaining_budget = cfg.max_llm_calls_per_batch - batch_calls_used
                if remaining_budget <= 0:
                    for rem in accepted[idx:]:
                        skipped_files.append(
                            {"path": rem["path"], "reason": "skipped (batch LLM budget reached)"}
                        )
                    break

                path = file_item["path"]
                _safe_enqueue("file_started", {"index": idx, "path": path})

                req = ReviewRequest(
                    code=file_item["content"],
                    filename=path,
                    language=file_item.get("language"),
                    mode=file_item["mode"],
                )
                collected_trace: list[AgentEvent] = []
                file_done_data: dict[str, Any] | None = None

                try:
                    for evt in run_review(
                        req,
                        settings=cfg,
                        cancel_event=cancel_event,
                        max_llm_calls_override=remaining_budget,
                        project_context=project_ctx,
                    ):
                        if cancel_event.is_set():
                            break
                        collected_trace.append(evt)
                        evt_payload = evt.model_dump()
                        evt_payload["file"] = path
                        evt_payload["file_index"] = idx
                        _safe_enqueue(evt.type, evt_payload)
                        if evt.type == "done" and evt.data is not None:
                            file_done_data = evt.data

                    if cancel_event.is_set():
                        break

                    if file_done_data is not None:
                        batch_calls_used += int(file_done_data.get("llm_calls_used") or 0)
                        if file_done_data.get("degraded"):
                            degraded_files.append(path)
                        file_results.append({"path": path, "result": file_done_data})
                        try:
                            save_review(
                                request=req,
                                result=file_done_data,
                                trace=collected_trace,
                                model=model_name,
                                provider=provider_name,
                            )
                        except Exception as exc:
                            logger.warning("Failed to save batch file history for %s: %s", path, exc)
                            warn_evt = make_event("warning", "storage", "Could not save review history")
                            warn_payload = warn_evt.model_dump()
                            warn_payload["file"] = path
                            warn_payload["file_index"] = idx
                            _safe_enqueue("warning", warn_payload)

                        _safe_enqueue(
                            "file_result",
                            {"index": idx, "path": path, "result": file_done_data},
                        )
                    else:
                        failed_files.append({"path": path, "message": "Review ended without a result."})
                        _safe_enqueue(
                            "file_error",
                            {"index": idx, "path": path, "message": "Review ended without a result."},
                        )
                except Exception as exc:
                    failed_files.append({"path": path, "message": str(exc)})
                    _safe_enqueue(
                        "file_error",
                        {"index": idx, "path": path, "message": str(exc)},
                    )

                if (
                    idx + 1 < len(accepted)
                    and cfg.batch_file_cooldown_seconds > 0
                    and not cancel_event.is_set()
                ):
                    cancel_event.wait(timeout=cfg.batch_file_cooldown_seconds)

            agg = combine_results(file_results)
            duration_ms = int((time.monotonic() - batch_start) * 1000)
            _safe_enqueue(
                "batch_done",
                {
                    "per_file_counts": [
                        {
                            "path": r["path"],
                            "finding_count": len(r["result"].get("findings") or []),
                            "degraded": bool(r["result"].get("degraded")),
                        }
                        for r in file_results
                    ],
                    "totals_by_severity": agg["counts_by_severity"],
                    "degraded_files": degraded_files,
                    "failed_files": failed_files,
                    "skipped_files": skipped_files,
                    "llm_calls_used": batch_calls_used,
                    "duration_ms": duration_ms,
                },
            )
        finally:
            review_guard.release()
            _safe_enqueue("__eof__", {})

    try:
        worker_thread = threading.Thread(target=_worker, daemon=True)
        worker_thread.start()
    except Exception:
        review_guard.release()
        raise

    async def event_generator() -> AsyncIterator[str]:
        try:
            while True:
                if await raw_request.is_disconnected():
                    cancel_event.set()
                    break
                try:
                    event_name, data_dict = await asyncio.wait_for(
                        queue.get(),
                        timeout=HEARTBEAT_INTERVAL_SECONDS,
                    )
                except asyncio.TimeoutError:
                    if await raw_request.is_disconnected():
                        cancel_event.set()
                        break
                    yield ": ping\n\n"
                    continue

                if event_name == "__eof__":
                    break
                yield _format_sse(event_name, json.dumps(data_dict))
        finally:
            cancel_event.set()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/reports/batch")
def export_batch_report(payload: BatchReportRequest) -> Response:
    """Export combined batch findings as Markdown, SARIF 2.1.0, or JSON."""
    entries = [
        {"path": sanitize_display_path(item.path) or "snippet.py", "result": item.result}
        for item in payload.results
    ]
    if payload.format == "md":
        content = to_markdown_batch(entries)
        return Response(content=content, media_type="text/markdown; charset=utf-8")
    if payload.format == "sarif":
        sarif_obj = to_sarif_batch(entries)
        return Response(
            content=json.dumps(sarif_obj, indent=2),
            media_type="application/sarif+json; charset=utf-8",
        )
    combined = {
        "summary": combine_results(entries),
        "results": [
            {"path": e["path"], "result": e["result"].model_dump() if isinstance(e["result"], ReviewResult) else e["result"]}
            for e in entries
        ],
    }
    return Response(
        content=json.dumps(combined, indent=2),
        media_type="application/json; charset=utf-8",
    )
