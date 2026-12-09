# Backend API & Streaming Contract

This reference documents the endpoints and JSON payloads consumed by the React frontend.

## Endpoints

- `GET /health` -> `{"status": "ok"}`
- `GET /config/status` -> `{provider, model, mock_mode, key_configured, max_code_chars, max_files_per_batch, max_zip_bytes, max_llm_calls_per_batch, github_fetch_enabled}`
- `POST /llm/test` -> `{ok, provider, model, mock_mode, reply}`
- `POST /tools/analyze` -> `{findings, metrics, chunks_count}` (static analysis only)
- `POST /review` -> `ReviewResult` + `trace` (`list[AgentEvent]`)
- `POST /review/stream` -> Server-Sent Events (`text/event-stream`)
- `POST /files/extract-zip` -> raw `application/zip` body -> `{files, skipped}`
- `POST /files/fetch-github` -> `{url}` -> `{source_type, files, skipped}`
- `POST /review/batch/estimate` -> `{files}` -> `{file_count, estimated_llm_calls, max_llm_calls_per_batch, over_confirm_threshold, over_batch_limit}`
- `POST /review/batch/stream` -> `{files}` -> sequential batch SSE stream (`text/event-stream`)
- `POST /reports/batch` -> `{format, results}` -> `markdown`, `json`, or `sarif` report download
- `GET /samples` -> list of `{id, display_name, filename, language, mode, description}`
- `GET /samples/{id}` -> sample metadata + `content`
- `GET /reviews?limit=&offset=&q=&degraded=&language=&since=` -> paginated `ReviewListResponse` (`total`, `limit`, `offset`, `items` without `result_json`/`trace_json`)
- `GET /reviews/{id}` -> full `ReviewDetailRecord` (`result`, `trace`, `code` if stored, `stored_code`)
- `DELETE /reviews/{id}` -> `{deleted: 1}` (404 if unknown, 400 on invalid UUID)
- `DELETE /reviews?confirm=true` -> `{deleted: N}` (400 if `confirm=true` is omitted)
- `GET /settings/history` -> `{store_code: bool}`
- `PUT /settings/history` -> `{store_code: bool}`

## Review History Privacy

- When `store_code` is `true` (default), finished reviews store `code`, `result`, and `trace` in SQLite (`REVIEW_DB_PATH`, default `backend/data/reviews.db`).
- When `store_code` is `false`, `code` is stored as `NULL`, `stored_code` is `false`, and `fixed_code` is stripped from all stored findings and trace events. API keys and request headers are never stored.

## Parallelism & CLI Reporting

- `SPECIALIST_CONCURRENCY` (`1–4`, default `2`) and `SPECIALIST_STAGGER_SECONDS` (default `0.5`) control bounded specialist execution; `SPECIALIST_CONCURRENCY=1` preserves sequential event order.
- `backend/app/reports.py` provides `to_markdown(result, filename)` and `to_sarif(result, filename)` (SARIF 2.1.0), used by `python -m codereview review`.

## SSE Stream (`POST /review/stream`)

Each message uses:

```text
event: <event_type>
data: <json>
```

Event types emitted during a review:
`started`, `tool_call`, `tool_result`, `thinking`, `plan`, `agent_start`, `finding`, `verify`, `agent_done`, `warning`, `done`, `error`, and a final `result` event whose `data` is the full `ReviewResult`. Heartbeat comments (`: ping`) are sent every 10 seconds if the stream is idle.

## Batch SSE Stream (`POST /review/batch/stream`)

- Acquires `review_guard` once for the entire batch (returns `429` if busy).
- Batch-level events: `batch_start` (`{total_files, max_llm_calls_per_batch, batch_timeout_seconds}`), `file_start` (`{file_index, path, language, mode}`), `file_done` (`{file_index, path, result}`), `file_skipped` (`{file_index, path, reason}`), `file_error` (`{file_index, path, message}`), and `batch_done` (`{total_files, completed_files, skipped_files, failed_files, total_findings, llm_calls_used, duration_ms}`).
- All inner single-file `AgentEvent` frames are forwarded with `file_index` and `path` attached.
- Limits: `MAX_FILES_PER_BATCH=10`, `MAX_ZIP_BYTES=2000000`, `MAX_ZIP_ENTRIES=500`, `MAX_UNCOMPRESSED_TOTAL_BYTES=5000000`, `MAX_COMPRESSION_RATIO=100`, `MAX_LLM_CALLS_PER_BATCH=40`, `BATCH_TIMEOUT_SECONDS=600`, `BATCH_FILE_COOLDOWN_SECONDS=2`, `GITHUB_FETCH_ENABLED=true`, `GITHUB_FETCH_TIMEOUT_SECONDS=10`, `GITHUB_MAX_BYTES=1000000`.

## Key Fields on `ReviewResult`

- `findings`: list of `Finding` objects sorted by severity then `line_start`
- `summary`: concise 2–3 sentence summary (prefixed with `"Partial review: ..."` when `degraded` is `true`)
- `counts_by_severity`: map of severity -> count
- `counts_by_category`: map of category -> count
- `llm_calls_used`: logical LLM calls consumed (excluding transient retries)
- `tools_called`: tool names executed during the review
- `duration_ms`: total review runtime in milliseconds
- `warnings`: human-readable warnings emitted during the review (including transient retries, fallback model usage, and budget/timeout notices)
- `degraded`: `true` if the planner, any specialist, or the verifier LLM failed or was skipped
- `failed_agents`: list of failed/incomplete agent names (e.g. `["security", "performance", "style"]`)

## `Finding.source` Values

- `"ruff"` — reported by Ruff
- `"bandit"` — reported by Bandit
- `"eslint"` — reported by ESLint (JavaScript / TypeScript)
- `"semgrep"` — reported by Semgrep (when `SEMGREP_ENABLED=true`)
- `"llm"` — reported by an LLM specialist
- `"ruff+bandit"`, `"ruff+llm"`, `"bandit+llm"`, `"ruff+bandit+llm"`, `"eslint+llm"`, `"semgrep+llm"`, `"eslint+semgrep"`, `"eslint+semgrep+llm"` — merged finding corroborated by multiple sources

## Dev-Only Failure Simulation (`MOCK_FAIL_AGENTS`)

For testing degraded reviews and retry warnings offline, set `MOCK_FAIL_AGENTS` in `backend/.env` (for example `MOCK_FAIL_AGENTS=security,style`). This setting is honored **only** when `LLM_PROVIDER=mock` (or when running in mock mode) and simulates HTTP 503 failures for the listed agents.

---

## Telemetry & Metrics Endpoints

Every review generates a `run_id` (UUID4 hex), included in the `started` SSE event (`data.run_id`), on `ReviewResult.run_id`, and used as the saved review `id` in `reviews`. Run and per-call telemetry (`review_runs` and `llm_calls` tables; no prompts, code, responses, or keys) are persisted once per review.

- `GET /metrics/runs?limit=20&offset=0`: Paginated list of `review_runs` records (newest first).
- `GET /metrics/runs/{run_id}`: Single `review_runs` record plus its ordered `llm_calls` rows (`404` if missing, `400` if invalid UUID).
- `GET /stats/summary`: Aggregate `total_runs`, `findings_by_severity`, `findings_by_category`, `avg_duration_ms`, `total_input_tokens`, `total_output_tokens`, `failure_rate`, `retry_rate`, and `avg_latency_ms_by_agent`.

Deleting a review (`DELETE /reviews/{id}` or `DELETE /reviews?confirm=true`) cascades to `review_runs` and `llm_calls`. Optional `LLM_PRICE_INPUT_PER_MTOK` and `LLM_PRICE_OUTPUT_PER_MTOK` env vars populate `est_cost` when set (null otherwise).

---

## Grounded Verification & Coverage Fields

- `Finding` optional fields: `evidence` (verbatim quote `<=3` lines), `confidence` (`high|medium|low`), `impact`, `verdict` (`confirmed|likely|uncertain`), `fix_validated` (`bool | null`), `tags` (`list[FindingTag]`, default `[]`).
- `ReviewResult` optional/defaulted fields: `uncertain_findings` (default `[]`, excluded from severity/category counts and SARIF; included in JSON and Markdown appendix), `coverage` (`chunks_total`, `chunks_reviewed`, `chars_total`, `chars_reviewed`, `truncated`).
