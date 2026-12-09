# Evaluation Report

## Live Gemini Status

- **`RUN_LIVE_TESTS=1 pytest -m live`:** **SKIPPED** (`GEMINI_API_KEY` not configured; `key_configured=False`).
- **Real Gemini eval (`evals/results/final_gemini.json` / `.md` vs `baseline_gemini_v0`):** **SKIPPED** (`GEMINI_API_KEY` not configured).
- **Real-world public-file & Zip batch Gemini check (`evals/realworld/`):** **SKIPPED** (`GEMINI_API_KEY` not configured).

Because no live Gemini API key is present in this environment, the measurements below reflect **mock mode** (`MockLLMClient` + real static analyzers `ruff` and `bandit`, plus `eslint` when configured).

---

## Mock-Mode Comparison (`baseline_mock` vs `final_mock`)

- **Command:** `backend/.venv/bin/python evals/run_eval.py --mode mock --compare evals/results/baseline_mock.json --output-prefix final_mock`
- **Artifacts:** `evals/results/final_mock.json`, `evals/results/final_mock.md`
- **Dataset:** 34 baseline cases (labeled Python/JS/TS, multi-function, clean, trap, prompt-injection) + 3 cross-file batch cases = **37 cases** (39 planted issues).

| Metric | `baseline_mock` (34 cases) | `final_mock` (37 cases) | Delta |
| --- | ---: | ---: | ---: |
| Recall | 91.7% (33/36) | 92.3% (36/39) | +0.6% |
| Precision | 94.3% (33/35) | 94.7% (36/38) | +0.5% |
| F1 | 93.0% | 93.5% | +0.6% |
| Clean + Trap FP rate | 33.3% (4/12) | 33.3% (5/15) | +0.0% |
| Duplicate rate | 2.6% | 4.7% | +2.1% |
| Severity accuracy (±1 level) | 100.0% | 100.0% | +0.0% |
| Python fix validity | 18.2% (4/22) | 16.7% (4/24) | -1.5% |
| Avg latency per case | 2079.00 ms | 838.10 ms | -1240.90 ms |
| Avg LLM calls per case | 5.76 | 3.35 | -2.41 |
| Tokens (in / out) | 0 / 0 (mock) | 0 / 0 (mock) | 0 / 0 |
| Failure / retry rate | 0.0% / 0.0% | 0.0% / 0.0% | 0.0% |

---

## Per-Stage Breakdown

### `baseline_mock` (34 cases)

| Stage | Recall | Precision | F1 | Clean+Trap FP Rate | Duplicate Rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| `static` | 55.6% | 64.5% | 59.7% | 22.2% | 36.8% |
| `specialists-raw` | 80.6% | 100.0% | 89.2% | 22.2% | 0.0% |
| `final` | 91.7% | 94.3% | 93.0% | 33.3% | 2.6% |

### `final_mock` (37 cases)

| Stage | Recall | Precision | F1 | Clean+Trap FP Rate | Duplicate Rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| `static` | 56.4% | 62.9% | 59.5% | 22.2% | 38.1% |
| `specialists-raw` | 82.0% | 100.0% | 90.1% | 22.2% | 0.0% |
| `final` | 92.3% | 94.7% | 93.5% | 33.3% | 4.7% |

---

## Honest Limitations (False Positives & Misses)

1. **Unmeasured live Gemini behavior:** Without `GEMINI_API_KEY`, real Gemini accuracy, token cost, verifier rejection quality, and prompt-injection resistance could not be measured in this environment.
2. **JS/TS semantic misses in mock mode:** `MockLLMClient` relies on Python `ast.parse` and regex heuristics; semantic JS bugs (`js_async_missing_await`, `js_multi_loop_and_null`) are missed when `ESLint` is disabled or unavailable (`0/1` and `0/2` in `final_mock`).
3. **Trap-file false positives (`33.3%` Clean+Trap FP rate):**
   - `trap_py_whitelisted_sql` (`1` FP): f-string SQL with a whitelisted table name triggers regex/SQL rules.
   - `trap_py_env_secret_name` (`1` FP): mock AST secret-name heuristic flags string assignments on variables matching `secret`/`token` names.
   - `trap_py_subprocess_list` (`3` FPs): Ruff/Bandit flag `subprocess` imports and safe `shell=False` list invocations (`S404`/`S603`/`B404`/`B603`).
4. **Python fix validity (`16.7%`):** Mock `fixed_code` snippets are static templates (e.g. generic `cursor.execute(...)` placeholders) that do not always preserve local variable names or indentation when spliced into arbitrary lines.
