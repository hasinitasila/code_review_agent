# Regression Feature & API Checklist

## UI & User-Visible Features
- [ ] App shell: Dashboard, New Review, History, Settings, Help; status/model indicators; light/dark theme, collapsible sidebar, responsive layout, and Ctrl/Cmd+K command palette.
- [ ] Review workspace: single-file code or diff input, sample picker, language selection, Zip/GitHub batch sources, editor controls, run/stop/clear/retry, and live progress.
- [ ] Live review: progress stages, activity summary, findings as they arrive, and a detailed agent trace drawer. Live analysis is a stage of New Review, not a separate results page.
- [ ] Findings: severity summary and risk score, search/filter/group/sort, uncertainty and coverage notices, finding navigation, dismissal with undo, and Markdown/JSON/patch exports.
- [ ] Finding detail: Problem/Fix/Diff tabs, read-only syntax-highlighted editor, line context, wrap and font controls, copy actions, and previous/next navigation.
- [ ] Safe fixes: preview validated changes, inspect conflicts, and explicitly confirm before replacing editor content. Saved reviews remain read-only.
- [ ] Batch results: per-file results and traces, batch summary, and combined Markdown/JSON/SARIF exports.
- [ ] History: search/filter/pagination, read-only saved-review detail, deletion, review comparison, and code-storage privacy setting.
- [ ] New review navigation: completed findings include a New review action that returns to the composer.
- [ ] CLI: `python -m codereview review` with JSON/Markdown/SARIF output, `--fail-on`, and `--no-history`.

## Backend API Endpoints
- [ ] `GET /health` — service health status
- [ ] `GET /config/status` — safe runtime provider/model/limits status (no secrets)
- [ ] `POST /llm/test` — smoke-test active LLM client
- [ ] `POST /tools/analyze` — static analysis tools only (`ruff`, `bandit`, chunker, metrics)
- [ ] `POST /review` — synchronous full review returning `ReviewResult` + `trace`
- [ ] `POST /review/stream` — SSE live review stream ending with `event: result`
- [ ] `POST /files/extract-zip` — in-memory safe `.zip` source extraction
- [ ] `POST /files/fetch-github` — public GitHub file or PR diff fetch (SSRF-validated)
- [ ] `POST /review/batch/estimate` — batch LLM call estimate & warnings
- [ ] `POST /review/batch/stream` — sequential multi-file SSE batch review
- [ ] `POST /reports/batch` — combined Markdown, JSON, or SARIF batch export
- [ ] `GET /samples` and `GET /samples/{id}` — demo samples catalog & content
- [ ] `GET /reviews`, `GET /reviews/{id}`, `DELETE /reviews/{id}`, `DELETE /reviews?confirm=true` — review history CRUD
- [ ] `GET /settings/history` and `PUT /settings/history` — `{store_code: bool}` privacy setting
