# Time-Boxed Security & Quality Audit

Scope: `backend/app/main.py`, `agent/state.py`, `agent/orchestrator.py`, `agent/verifier.py`, `agent/prompts.py`, `llm/retry.py`, `files/github_fetch.py`, `files/zip_extract.py`, `storage.py`, `review_guard.py`, `tools/registry.py`, `tools/static_analysis.py`, `tools/analyzers/*`.

Tools run: `ruff check --select F,B,SIM,C901,S backend/app`, `bandit -r backend/app -q`.

| File | Problem | Severity | Status |
| --- | --- | --- | --- |
| `backend/app/agent/prompts.py` | `wrap_untrusted_code()` did not neutralize literal `<<<END_UNTRUSTED_CODE>>>` / `<<<UNTRUSTED_CODE` inside code and inserted `label` unescaped | High | Fixed (`_neutralize_code_delimiters`, `_sanitize_delimiter_label` + regression test) |
| `backend/app/agent/verifier.py` | Over-broad `except (LLMError, Exception)` swallowed unexpected programming errors | Medium | Fixed (narrowed to `except (LLMError, ValueError)` + regression test) |
| `backend/app/agent/orchestrator.py`, `verifier.py` | Direct `state.warnings.append(...)` bypassed `ReviewRunState._lock` | Medium | Fixed (switched all 6 sites to `state.add_warning(...)`) |
| `backend/app/agent/orchestrator.py` | Parallel specialist `ThreadPoolExecutor` did not cancel queued futures on `state.is_cancelled()` | Medium | Fixed (added `for fut in futures: fut.cancel()` on cancellation) |
| `backend/app/main.py` | `/review/stream` did not release `review_guard` if `worker_thread.start()` raised | Medium | Fixed (wrapped `worker_thread.start()` with `try/except` releasing guard + regression test) |
| `backend/app/tools/analyzers/semgrep_analyzer.py` | `safe_name` used raw `Path(filename).name` without character/dotfile sanitization | Medium | Fixed (sanitized characters and stripped leading `.` + regression test) |
| `backend/app/files/zip_extract.py` | `raise ZipValidationError(...)` in `except RuntimeError` lacked `from exc` (`B904`) | Low | Fixed (`from exc`) |
| `backend/app/agent/verifier.py`, `llm/retry.py` | Unused imports (`merge_finding_sources`, `LLMError`) (`F401`) | Low | Fixed (removed unused imports) |
| `backend/app/agent/orchestrator.py`, `files/github_fetch.py`, `files/zip_extract.py`, `llm/gemini_client.py` | High cyclomatic complexity (`C901` > 10) in `run_review`, `fetch_github`, `extract_zip`, etc. | Low | Deferred (architectural refactor out of scope for defect-only audit) |
| `backend/app/storage.py` | `S608` / Bandit `B608` flagged `WHERE {where_sql}` f-string | Info | Verified safe (only hardcoded clauses; all user inputs bound as `?` parameters) |
| `backend/app/llm/retry.py` | `B039` flagged `ContextVar(..., default=RetryRuntimeContext())` | Info | Verified safe (`RetryRuntimeContext` is `@dataclass(frozen=True)`) |
