# Performance & Efficiency Comparison (`--quick`, 10-case subset)

Measured in **mock mode** (`MockLLMClient` + static tools) using `evals/run_eval.py --mode mock --quick` and the perf SQLite DB (`review_runs` / `llm_calls`). Real Gemini measurement was skipped because `GEMINI_API_KEY` is not configured.

| Metric | Before (LLM Planner) | After (Deterministic Planner + Routing) | Delta |
| --- | ---: | ---: | ---: |
| Recall | 100.0% | 100.0% | +0.0% |
| Precision | 91.7% | 91.7% | +0.0% |
| F1 | 95.7% | 95.7% | +0.0% |
| Clean + Trap FP rate | 0.0% | 0.0% | +0.0% |
| Duplicate rate | 8.3% | 8.3% | +0.0% |
| Severity accuracy (±1) | 100.0% | 100.0% | +0.0% |
| Avg duration per case | 2076.40 ms | 819.30 ms | -1257.10 ms |
| Avg LLM calls per case | 5.60 | 3.00 | -2.60 |
| Tokens (in / out) | 0 / 0 (mock) | 0 / 0 (mock) | 0 / 0 |

## Acceptance Check
- **At least 1 fewer LLM call per review:** PASS (`-2.60` calls/review).
- **No increase in average tokens:** PASS in mock mode (`0` tokens; live Gemini unmeasured due to missing key).
- **Quick F1 drops by no more than 0.03:** PASS (`+0.0%` delta).

## Grounded Verification & Confidence Gating (`--quick`, mock mode)

| Metric | Before (Deterministic Planner) | After (Evidence + Decisions Verifier + Gating) | Delta |
| --- | ---: | ---: | ---: |
| Recall | 100.0% | 100.0% | +0.0% |
| Precision | 91.7% | 91.7% | +0.0% |
| F1 | 95.7% | 95.7% | +0.0% |
| Avg duration per case | 819.30 ms | 820.70 ms | +1.40 ms |
| Avg LLM calls per case | 3.00 | 3.00 | +0.00 |

- Note: In mock mode (`GEMINI_API_KEY` missing), `MockLLMClient` emits verbatim evidence and `confirmed` decisions, so precision/verifier-token delta is `0` (`recall` drop `0.0% <= 0.03` met; live Gemini precision/token delta unmeasured due to missing key).

## Progressive Project Context (`--quick` + 3 cross-file batch cases, mock mode)

| Metric | Before (Prompt 8) | After (Project Context) | Delta |
| --- | ---: | ---: | ---: |
| Recall (`--quick`) | 100.0% | 100.0% | +0.0% |
| Precision (`--quick`) | 91.7% | 91.7% | +0.0% |
| F1 (`--quick`) | 95.7% | 95.7% | +0.0% |
| Avg duration per case | 820.70 ms | 821.10 ms | +0.40 ms |
| Avg LLM calls per case | 3.00 | 3.00 | +0.00 |
| Cross-file batch cases detected | — | 3/3 (`cf_py_sqli`, `cf_py_eval`, `cf_js_xss`) | — |

- Note: In mock mode (`GEMINI_API_KEY` missing), average input tokens are `0` (live token delta unmeasured due to missing key); `CONTEXT_MAX_CHARS=2500` caps specialist/verifier context per call. Cross-file cases `3/3` detected.

## Specialist Prompts, Tags & Analyzer Severities (`--quick`, mock mode)

| Metric | Before (Prompt 9) | After (Prompt 10) | Delta |
| --- | ---: | ---: | ---: |
| Recall (`--quick`) | 100.0% | 100.0% | +0.0% |
| Precision (`--quick`) | 91.7% | 91.7% | +0.0% |
| F1 (`--quick`) | 95.7% | 95.7% | +0.0% |
| Clean + Trap FP rate | 0.0% | 0.0% | +0.0% |
| Avg duration per case | 821.10 ms | 828.60 ms | +7.50 ms |
| Avg LLM calls per case | 3.00 | 3.00 | +0.00 |
| System prompt size (all 4 categories) | — | 2,005–2,191 chars (~501–547 tokens @ 4 chars/tok) | <= 600 tokens |
| Tokens per review (perf DB) | 0 (mock) | 0 (mock) | 0 (<= 10%) |

- Note: In mock mode (`GEMINI_API_KEY` missing), perf DB `input_tokens` / `output_tokens` are `None` (`0`); live token delta is unmeasured due to missing key. Acceptance checks: F1 `95.7% >= 95.7%` (PASS), FP rate `0.0% <= 0.0%` (PASS), mock tokens delta `0 <= 10%` (PASS), specialist system prompts `<= 600` tokens (PASS).
