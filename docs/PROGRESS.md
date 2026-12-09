# Progress Log

## 2026-12-09 — Baseline import, rules, docs, test fixes, and secret hygiene
- Initialized git repo and committed baseline as `chore: import baseline` (verified no `.env` or keys staged).
- Added `docs/DEV_RULES.md`, `docs/PROGRESS.md`, `docs/BASELINE.md`, and `docs/FEATURES.md` (31 lines).
- Updated `.gitignore` to ignore `.env.*` (keeping `!.env.example`) alongside `.env` and `backend/data/*.db`.
- Fixed `test_always_failing_client_marks_degraded_and_returns_static_findings` and `test_partial_specialist_failure_lists_failed_agents` in `backend/tests/test_resilience.py` by setting `specialist_concurrency=1` (simplest option keeping both `failed_agents` order and `summary` text deterministic without touching product code).
- Added `backend/tests/test_no_secrets.py` scanning text files for `AIza...` / `GEMINI_API_KEY=` and asserting fake keys never leak in `/config/status`, `/llm/test`, `/review`, or logs.
- New env vars / endpoints / schema fields: none.
- Commands: `backend/.venv/bin/python -m pytest -q` (80 passed), `cd backend && .venv/bin/python -m pytest -q tests/test_no_secrets.py` (3 passed), `cd frontend && npm install && npm test && npm run lint && npm run build` (41 tests, 0 lint issues, built).
- Known issues: none; `vitest` required unsandboxed execution due to sandbox `EPERM` on parent-dir `package.json` lookup.

## 2026-12-09 — Gemini diagnostics script, live tests, and verifier-failure test
- Added `scripts/gemini_diagnose.py` (loads settings via `app.config`, checks key presence safely, and covers auth, SDK model listing, `ReviewPlan`/`SpecialistTurn`/`VerifierOutput` JSON+token checks, and full review via `run_review_with_trace`).
- Added `backend/tests/live/test_gemini_live.py` (`@pytest.mark.live`, skipped unless `RUN_LIVE_TESTS=1`, <=8 API calls total) and registered `live` marker in `backend/pytest.ini`.
- Added `test_verifier_failure_degrades_gracefully_with_deterministic_dedup` in `backend/tests/test_resilience.py` to cover verifier-only failure fallback.
- New env vars / endpoints / schema fields: `RUN_LIVE_TESTS` (test gating env var; no API/schema changes).
- Blocked: live Gemini measurement/fixes (Step 2) and `RUN_LIVE_TESTS=1 pytest -m live` could not execute because `GEMINI_API_KEY` is missing (`key_configured=False`); no model/schema/timeout changes were guessed without measurement.
- Commands: `backend/.venv/bin/python scripts/gemini_diagnose.py` (exit 1, missing key message), `cd backend && .venv/bin/python -m pytest -q` (81 passed, 3 skipped), `cd backend && .venv/bin/python -m pytest -q tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Cross-platform README, check.sh, and GitHub Actions CI
- Rewrote `README.md` setup for macOS (`zsh`) and Windows (`PowerShell`) with code-grounded prerequisites (Python 3.10+, Node.js 22.12.0+ from `frontend/package-lock.json` `vitest` engines, Git), removed hardcoded `D:\` paths, added Architecture component table, Gemini API key section, and Troubleshooting table (including missing-key failure from Prompt 2), and trimmed already-implemented items from "What I Would Build Next".
- Added `scripts/check.sh` (equivalent to `scripts/check.ps1`) and `.github/workflows/ci.yml` (mock-only backend `pytest` + frontend test, lint, build).
- New env vars / endpoints / schema fields: none.
- Verified on macOS (`zsh`): `./scripts/check.sh` (81 passed/3 skipped backend, 41 frontend tests, 0 lint errors, build ok), `backend/.venv/bin/python -m codereview review samples/buggy_app.py --format sarif --fail-on high --no-history` (exit 1 on high findings), `backend/.venv/bin/python scripts/gemini_diagnose.py` (exit 1, missing key), `tests/test_no_secrets.py` (3 passed).
- Untested (Windows `PowerShell` host unavailable on macOS): `scripts/check.ps1`, `.venv\Scripts\Activate.ps1`, `.\.venv\Scripts\python.exe` commands, and `.github/workflows/ci.yml` GitHub runner execution.

## 2026-12-09 — Time-boxed backend audit and targeted defect fixes
- Ran `ruff check --select F,B,SIM,C901,S backend/app` and `bandit -r backend/app -q`; documented all findings and deferred `C901` refactors in `docs/AUDIT.md`.
- Fixed prompt injection in `backend/app/agent/prompts.py` (`wrap_untrusted_code()` now neutralizes literal `<<<END_UNTRUSTED_CODE>>>` / `<<<UNTRUSTED_CODE` and sanitizes `label`).
- Narrowed `backend/app/agent/verifier.py` exception handler from `(LLMError, Exception)` to `(LLMError, ValueError)`, used thread-safe `state.add_warning()` across `orchestrator.py` and `verifier.py`, cancelled queued specialist futures on cancellation in `orchestrator.py`, wrapped `/review/stream` thread start in `backend/app/main.py` to release `review_guard`, sanitized `safe_name` in `semgrep_analyzer.py`, chained `B904` in `zip_extract.py`, and removed unused imports.
- Added 4 regression tests in `backend/tests/test_audit_regressions.py` and updated `test_resilience.py` import of `merge_finding_sources` from `app.agent.dedup`.
- New env vars / endpoints / schema fields: none.
- Commands: `./scripts/check.sh` (all PASS: 85 backend passed / 3 live skipped, 41 frontend tests, 0 lint errors, build ok), `tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Run & LLM call telemetry, schema v2 migration, and metrics endpoints
- Generated `run_id` (`uuid4().hex`) at review start (`started` event `data.run_id`, optional `ReviewResult.run_id`, and `save_review` `id` = `run_id`).
- Bumped SQLite `SCHEMA_VERSION` to `2` in `backend/app/storage.py` adding `review_runs` and `llm_calls` tables (no prompts/code/responses/keys stored), migrating v1 DBs cleanly, and cascading deletes from `DELETE /reviews/{id}` and `DELETE /reviews?confirm=true`.
- Instrumented `ReviewRunState.call_llm_json` in `backend/app/agent/state.py` using `on_usage` / `on_retry` hooks in `backend/app/llm/retry.py` and `usage_metadata` in `backend/app/llm/gemini_client.py`; `orchestrator.py` persists metrics once on completion without failing reviews on DB errors.
- Added `GET /metrics/runs`, `GET /metrics/runs/{run_id}`, and `GET /stats/summary` in `backend/app/main.py` and documented them in `docs/API.md`.
- New env vars / endpoints / schema fields: `LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK`; `GET /metrics/runs`, `GET /metrics/runs/{run_id}`, `GET /stats/summary`; `ReviewResult.run_id`.
- Commands: `cd backend && .venv/bin/python -m pytest -q tests/test_metrics_and_stats.py` (6 passed), `./scripts/check.sh` (91 backend passed / 3 skipped, 41 frontend tests, 0 lint errors, build ok), `tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Expanded eval dataset (34 cases), metrics, stage breakdown, and mock baseline
- Added 14 dataset cases to `evals/dataset/` & `manifest.json`: 8 multi-function bug files (6 Python, 2 JS) and 6 false-positive trap files (4 Python, 2 JS).
- Extended `evals/run_eval.py` & `scripts/eval.ps1`: added F1, clean+trap FP rate, duplicate rate, severity accuracy (±1), Python fix validity (`ast.parse` + ruff/bandit), perf-DB token/failure/retry stats, `--stage static|final|all` (reporting `static`, `specialists-raw`, `final`), `--quick` (10-case subset), and `--compare <baseline.json>`.
- Blocked: real Gemini baseline (`baseline_gemini_v0.*`) skipped because `GEMINI_API_KEY` is missing; ran full 34-case mock baseline (`evals/results/baseline_mock.json` & `.md`).
- Mock baseline (34 cases): Recall=91.7% (33/36), Precision=94.3% (33/35), F1=93.0%, CleanFP=0/3, TrapFP=4/6 (Clean+Trap FP rate=33.3%), Duplicate=2.6%, SeverityAcc=100.0%, PyFixValid=18.2% (4/22), AvgDuration=2079.0ms, AvgCalls=5.76; Stage F1: static=59.7%, specialists-raw=89.2%, final=93.0%.
- Commands: `cd backend && .venv/bin/python -m pytest -q tests/test_eval_runner.py` (9 passed), `backend/.venv/bin/python evals/run_eval.py --mode mock` (exit 0), `./scripts/check.sh` (94 backend passed / 3 skipped, 41 frontend tests, 0 lint, build ok), `tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Deterministic planner, chunk routing/prioritization, and coverage metadata
- Replaced LLM planner with deterministic `plan_review(metrics, chunks, static_findings, language)` in `backend/app/agent/orchestrator.py` (always `bug`+`security`, `performance` on loops/comprehensions/I/O, `style` only when static style findings exist), keeping `thinking` and `plan` SSE events; removed `build_planner_prompts` from `prompts.py` and `ReviewPlan` handling from `mock_client.py`.
- Added per-category chunk routing (`select_chunks_for_category`), static-finding/complexity chunk prioritization (`prioritize_chunks`), optional `ReviewResult.coverage` (`ReviewCoverage` in `schemas.py`), and compact chunk-filtered static findings in `specialists.py`.
- Measured `--quick` before vs. after (mock mode; live Gemini skipped due to missing `GEMINI_API_KEY`) in `docs/PERF.md`: Avg LLM calls `5.60 -> 3.00` (`-2.60`), Avg duration `2076.40ms -> 819.30ms` (`-1257.10ms`), F1 `95.7% -> 95.7%` (`+0.0%`).
- New env vars / endpoints / schema fields: `ReviewResult.coverage` (`ReviewCoverage`: `chunks_total`, `chunks_reviewed`, `chars_total`, `chars_reviewed`, `truncated`).
- Commands: `cd backend && .venv/bin/python -m pytest -q tests/test_resilience.py` (12 passed), `evals/run_eval.py --mode mock --quick --compare evals/results/quick_before.json` (exit 0), `./scripts/check.sh` (95 backend passed / 3 skipped, 41 frontend tests, 0 lint, build ok), `tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Evidence verification, decisions-only verifier, confidence gating, and fix validation
- Extended `schemas.py` & `prompts.py`: `SpecialistFindingItem` requires `evidence`, `confidence`, `impact`; `Finding` gains optional `evidence`, `confidence`, `impact`, `verdict`, `fix_validated`; `ReviewResult` gains `uncertain_findings` (default `[]`); `VerifierOutput` emits `decisions` (`keep|reject|merge_into`, `merge_target`, `verdict`, `severity`, `reason <= 25 words`) + `summary` using +/-6 line merged code windows (capped at 6000 chars).
- Added `backend/app/agent/evidence.py` (`verify_evidence`: whitespace-normalized check within ±2 lines, unique-match relocation, drop `"evidence not found"`; static findings skip).
- Updated `dedup.py` (`merge_two_findings`), `verifier.py` (`apply_verifier_decisions`, `apply_confidence_gating` with named constants, `validate_python_fixes`, deterministic fallback), `reports.py` (Markdown appendix for `uncertain_findings`, excluded from SARIF, `to_patch` excluding `fix_validated=False`), `storage.py`, `mock_client.py`, and `docs/API.md`.
- Added 6 unit tests in `backend/tests/test_evidence_and_gating.py` (6 passed).
- `--quick` vs baseline (mock mode; live Gemini skipped due to missing `GEMINI_API_KEY`): Recall 100.0%, Precision 91.7% (+0.0%), F1 95.7%, AvgDuration 820.7ms, AvgCalls 3.00 (recorded in `docs/PERF.md`).
- Commands: `./scripts/check.sh` (101 backend passed / 3 skipped, 41 frontend tests, 0 lint, build ok), `tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Per-file symbol index, project context, progressive injection, and cross-file evals
- Added `backend/app/context/symbols.py` (`extract_file_symbols` for Python AST and JS/TS via `js_ts_parser` + regex) and `backend/app/context/project_context.py` (`build_project_context`, `build_single_file_context`, `classify_file_role`, `get_specialist_context`, `get_verifier_finding_context`).
- Wired progressive context into `prompts.py`, `specialists.py`, `verifier.py`, `orchestrator.py` (emitting `"Built project context"` trace event), and batch `/review/batch/stream` in `main.py` (computed once per batch in memory, capped by `CONTEXT_MAX_CHARS=2500`).
- Added `backend/tests/test_project_context.py` (3 tests) and 3 cross-file eval cases (`cf_py_sqli`, `cf_py_eval`, `cf_js_xss`) in `evals/dataset/cross_file/` + `manifest.json` with `run_batch_sync` in `evals/run_eval.py`.
- New env vars / endpoints / schema fields: `CONTEXT_MAX_CHARS=2500` in `config.py` and `backend/.env.example`.
- `--quick` + cross-file (mock mode; live tokens unmeasured due to missing `GEMINI_API_KEY`): Recall 100.0%, Precision 91.7%, F1 95.7%, cross-file detected 3/3 (recorded in `docs/PERF.md`).
- Commands: `cd backend && .venv/bin/python -m pytest -q tests/test_project_context.py tests/test_eval_runner.py` (12 passed), `./scripts/check.sh` (104 backend passed / 3 skipped, 41 frontend tests, 0 lint, build ok), `tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Finding tags, rewritten specialist prompts, and analyzer severity fixes
- Added `FindingTag` (`auth`, `authz`, `sql`, `input-validation`, `error-handling`, `concurrency`, `resource-leak`, `deps-config`, `maintainability`, `api-design`) and optional `tags: list[FindingTag] = []` on `Finding` (`schemas.py`), `SpecialistFindingItem` (`prompts.py`), `specialists.py`, `dedup.py`, and `mock_client.py`.
- Rewrote specialist system prompts through shared `build_specialist_system_prompt` in `backend/app/agent/prompts.py` with scope, inspection areas, evidence rules, 4 false-positive exclusions, valid/non-finding examples, severity rubric, fix rules, and max 6 findings (2,005–2,191 chars, ~501–547 tokens).
- Fixed analyzer category/severity mappings: Ruff `S101`/`S311`/`S404`/`S603`/`S607` -> `security`/`low`, `B007` -> `style`/`low` (`static_analysis.py`); ESLint `no-unused-vars`, `@typescript-eslint/no-unused-vars`, `@typescript-eslint/no-explicit-any` and all `style` rules -> `style`/`low` (or `info`), `eqeqeq` -> `bug`/`medium` (`eslint_analyzer.py`).
- Added `backend/tests/test_prompts_tags_and_mappings.py` (3 passed); `--quick` vs Prompt 9: F1 `95.7%` (+0.0%), Clean+Trap FP `0.0%` (+0.0%), mock tokens `0` (recorded in `docs/PERF.md`; live perf-DB token check skipped due to missing `GEMINI_API_KEY`).
- New env vars / endpoints / schema fields: `FindingTag`, `Finding.tags`, `SpecialistFindingItem.tags`.
- Commands: `pytest -q tests/test_prompts_tags_and_mappings.py` (3 passed), `evals/run_eval.py --mode mock --quick --compare evals/results/quick_ctx.json` (exit 0), `./scripts/check.sh`, `tests/test_no_secrets.py`.

## 2026-12-09 — Frontend HashRouter, AppShell sidebar, ReviewProvider, and route pages
- Added `react-router-dom` (`HashRouter`) in `frontend/package.json` and wired routes `/`, `/new`, `/review/live`, `/reviews`, `/reviews/:id`, `/settings`, `/help` in `frontend/src/App.jsx`.
- Created `ReviewProvider` (`frontend/src/context/ReviewContext.jsx` + `useReviewContext.js`) lifting live/batch review hooks, history, samples, backend status, layout prefs, and theme to the root so navigation never aborts active streams.
- Created `AppShell` (`frontend/src/components/AppShell.jsx` + `.css`) with a responsive left sidebar (top bar under 900px) linking Dashboard, New Review, Review (visible only while a run exists), History, Settings, and Help.
- Created `ReviewWorkspace` and thin route pages (`DashboardPage`, `NewReviewPage`, `LiveReviewPage`, `HistoryPage` with `HistoryDrawer` `inline` mode, `SavedReviewPage`, `SettingsPage`, `HelpPage` with `HowItWorks` expanded) without altering hook or lib logic.
- Updated component tests (`App.test.jsx`, `step11History.test.jsx`, `step12MultiLang.test.jsx`, `step14bcBatch.test.jsx`, `recoveryAndTrace.test.jsx`, `theme.test.jsx`) for the routed layout while leaving lib and reducer tests untouched.
- Commands: `cd frontend && npm test && npm run lint && npm run build` (41 tests, 0 lint warnings/errors, built), `cd backend && .venv/bin/python -m pytest -q tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Frontend page implementations, live stepper, CSS bars, and per-page tests
- Implemented `DashboardPage` (`GET /stats/summary` + `GET /reviews?limit=5`) with stat tiles (total reviews, total findings, avg duration), CSS-bar severity distribution, recent runs with `complete`/`degraded`/`failed` badges, and `New review` CTA.
- Enhanced `NewReviewPage` with `"Review configuration"` summary (`provider`, `model`, limits, batch call estimate) and collapsible `Demo replay` in `ReviewWorkspace`; exposed `keyConfigured` boolean in `useBackendStatus.js` and `ReviewContext.jsx`.
- Implemented `LiveReviewPage` with 6-stage pipeline stepper, per-specialist status/duration badges, elapsed time, live finding count, warnings/errors, `Cancel` button, expandable `Detailed trace`, and auto-switching to `Findings` when done.
- Updated `HistoryPage`, `SettingsPage` (read-only `provider`/`model`/`key_configured` boolean/limits, privacy toggle, theme/layout controls), and `HelpPage` with loading, empty, error, and backend-offline states.
- Added `frontend/src/__tests__/pages.test.jsx` (7 tests) covering success, empty, error, and offline states across all pages.
- Commands: `cd frontend && npm test && npm run lint && npm run build` (48 tests, 0 lint warnings/errors, built), `cd backend && .venv/bin/python -m pytest -q tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Split FindingsTab components, filters, uncertain/coverage UI, and keyboard nav
- Split `FindingsTab.jsx` into `findings/` subcomponents (`SeverityDonut.jsx`, `severityMeta.js`, `FindingsFilters.jsx`, `FindingList.jsx`, `FindingRow.jsx`, `FindingDetail.jsx`, `UncertainFindingsSection.jsx`) reusing read-only `CodeEditor`/`CodeMirrorView` for evidence and `buildFixDiff` diffs.
- Extended `findingsOrganizer.js` (`filterFindings` for tag, source `static`/`llm`, verdict, batch file, search; `formatFindingMarkdown` for per-finding Markdown copy) and `applyFixes.js` (`planFixes` skips `fix_validated === false`).
- Added collapsed `Uncertain observations` (unverified) section, `Coverage notice` banner when `coverage.truncated`, `fix_validated === false` warning, and `j`/`k`/`Enter` keyboard navigation + `prefers-reduced-motion` rules.
- Checked `1440px`, `1024px`, and `390px` in browser (found horizontal overflow from long URLs and multi-pane grid widths); applied CSS `minmax(0, ...)` tracks, `overflow-wrap: anywhere`, and responsive stacking under `1200px`/`1120px`/`540px`. Re-verification in browser subagent was blocked by `429 RESOURCE_EXHAUSTED` quota.
- Added `frontend/src/__tests__/findingsTab.test.jsx` (3 tests); `cd frontend && npm test && npm run lint && npm run build` (51 tests, 0 lint warnings/errors, built), `tests/test_no_secrets.py` (3 passed).

## 2026-12-09 — Final verification, evaluation report, docs sync, and git audit
- Executed `./scripts/check.sh`: Backend `107 passed, 3 live skipped`; Frontend Vitest `13 files / 51 tests passed`; oxlint `0 warnings, 0 errors` (`69` files); Vite build `91ms`.
- Executed full 37-case mock eval (`evals/results/final_mock.json` / `.md` vs `baseline_mock.json`): Recall `92.3%` (+0.6%), Precision `94.7%` (+0.5%), F1 `93.5%` (+0.6%), Clean+Trap FP `33.3%`, AvgDuration `838.1ms` (-1240.9ms), AvgCalls `3.35` (-2.41).
- Wrote `docs/EVALUATION.md` and synced `README.md`, `docs/API.md`, and `docs/PLAN.md` to final state.
- Blocked/skipped: `RUN_LIVE_TESTS=1 pytest -m live`, `final_gemini` eval, and real-world Gemini check (`GEMINI_API_KEY` unset, `key_configured=False`); Browser E2E re-verification hit `429 RESOURCE_EXHAUSTED` quota.
- Git audit: `git ls-files | grep -E "\.env$|\.db$"` empty; `git log -p | grep -E "AIza[0-9A-Za-z_-]{35}"` empty; `tests/test_no_secrets.py` (`3 passed`).

## 2026-12-09 — Review workspace and documentation refresh
- Consolidated compose, live analysis, trace, and completed findings into the New Review workflow; retained `/review/live` as a redirect for old links.
- Updated the responsive finding detail with Problem/Fix/Diff code views, accessible navigation, copy/wrap/font controls, and guarded fix previews; added a New review return action.
- Refreshed root and frontend READMEs, feature inventory, plan, and demo guide to describe the current routes and review workflow.
- Verification: frontend Vitest (53 passed), Oxlint (passed), Vite build (passed with a >500 kB chunk advisory), and `git diff --check` (passed).
