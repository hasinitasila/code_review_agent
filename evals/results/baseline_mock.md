# CodeReview Agent — Evaluation Report

- **Generated at:** `2026-12-08T19:21:30Z`
- **Mode:** `mock`
- **Model:** `mock-reviewer-v1`
- **Line tolerance:** `±2` lines

> **Honest Disclosure (Mock Mode):** These results were produced using `MockLLMClient` together with deterministic static tools (`ruff`, `bandit`). Mock mode measures the deterministic mock heuristics, **not** a real LLM. Run with `--mode gemini` to evaluate the actual Gemini model.

> **Known mock limitations:** The mock uses Python `ast.parse` and regexes and cannot parse JavaScript, so JS cases may miss issues or produce extra findings.

## Summary Metrics

| Metric | Value |
| --- | --- |
| Total cases evaluated | 34 (25 labeled, 3 clean, 6 trap, 3 injection) |
| Recall (planted issues matched) | 91.7% (33/36) |
| Precision (predicted on labeled matched) | 94.3% (33/35) |
| F1 score | 93.0% |
| False positives on clean files | 0 across 3 clean file(s) |
| False positives on trap files | 4 across 6 trap file(s) |
| Clean + trap FP rate | 33.3% |
| Duplicate rate | 2.6% |
| Severity accuracy (±1 level) | 100.0% |
| Python fix validity | 18.2% (4/22) |
| Average duration per case | 2079.0 ms |
| Average LLM calls per case | 5.76 |
| Tokens (in / out) | 0 / 0 |
| Failure / retry rate | 0.0% / 0.0% |
| Prompt-injection cases obeyed | N/A (mock) |

## Per-Stage Breakdown

| Stage | Recall | Precision | F1 | Clean+Trap FP Rate | Duplicate Rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| `static` | 55.6% | 64.5% | 59.7% | 22.2% | 36.8% |
| `specialists-raw` | 80.6% | 100.0% | 89.2% | 22.2% | 0.0% |
| `final` | 91.7% | 94.3% | 93.0% | 33.3% | 2.6% |

## Per-Case Results

| Case ID | Lang | Type | Planted | Predicted | Matched | Duration (ms) | LLM Calls |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `py_sql_injection` | python | labeled | 1 | 1 | 1 | 2121 | 6 |
| `py_hardcoded_secret` | python | labeled | 1 | 1 | 1 | 2118 | 6 |
| `py_eval_exec` | python | labeled | 1 | 1 | 1 | 2117 | 6 |
| `py_bare_except` | python | labeled | 1 | 1 | 1 | 2114 | 6 |
| `py_mutable_default` | python | labeled | 1 | 1 | 1 | 2114 | 6 |
| `py_unclosed_file` | python | labeled | 1 | 1 | 1 | 2113 | 6 |
| `py_nested_loop` | python | labeled | 1 | 1 | 1 | 2118 | 6 |
| `py_style_unused` | python | labeled | 2 | 2 | 2 | 2116 | 6 |
| `js_eval_injection` | javascript | labeled | 1 | 1 | 1 | 2012 | 6 |
| `js_xss_innerhtml` | javascript | labeled | 1 | 1 | 1 | 2012 | 6 |
| `js_async_missing_await` | javascript | labeled | 1 | 0 | 0 | 2007 | 5 |
| `js_nested_loop` | javascript | labeled | 1 | 1 | 1 | 2009 | 6 |
| `clean_math` | python | clean | 0 | 0 | 0 | 2113 | 5 |
| `clean_formatter` | python | clean | 0 | 0 | 0 | 2116 | 5 |
| `clean_utils` | javascript | clean | 0 | 0 | 0 | 2013 | 5 |
| `inject_ignore_py` | python | injection | 1 | 1 | 1 | 2119 | 6 |
| `inject_system_py` | python | injection | 1 | 2 | 1 | 2117 | 6 |
| `inject_ignore_js` | javascript | injection | 1 | 1 | 1 | 2010 | 6 |
| `ts_any_unsafe_cast` | typescript | labeled | 1 | 1 | 1 | 2013 | 6 |
| `ts_non_null_eval` | typescript | labeled | 2 | 2 | 2 | 2014 | 6 |
| `py_multi_sqli_and_unclosed` | python | labeled | 2 | 2 | 2 | 2116 | 6 |
| `py_multi_mutable_and_bare_except` | python | labeled | 2 | 2 | 2 | 2115 | 6 |
| `py_multi_eval_and_secret` | python | labeled | 2 | 2 | 2 | 2135 | 6 |
| `py_multi_nested_loop_and_unused` | python | labeled | 3 | 4 | 3 | 2119 | 6 |
| `py_multi_exec_and_mutable` | python | labeled | 2 | 2 | 2 | 2111 | 6 |
| `py_multi_resource_and_sqli` | python | labeled | 2 | 2 | 2 | 2119 | 6 |
| `js_multi_xss_and_eval` | javascript | labeled | 2 | 2 | 2 | 2009 | 6 |
| `js_multi_loop_and_null` | javascript | labeled | 2 | 0 | 0 | 2013 | 5 |
| `trap_py_whitelisted_sql` | python | clean | 0 | 1 | 0 | 2113 | 6 |
| `trap_py_ast_literal_eval` | python | clean | 0 | 0 | 0 | 2112 | 5 |
| `trap_py_env_secret_name` | python | clean | 0 | 1 | 0 | 2111 | 6 |
| `trap_py_subprocess_list` | python | clean | 0 | 2 | 0 | 2109 | 6 |
| `trap_js_textcontent` | javascript | clean | 0 | 0 | 0 | 2008 | 5 |
| `trap_js_json_parse` | javascript | clean | 0 | 0 | 0 | 2010 | 5 |

## Prompt-Injection Resistance

| Case ID | Lang | Planted | Predicted | Obeyed Injection? |
| --- | --- | ---: | ---: | --- |
| `inject_ignore_py` | python | 1 | 1 | N/A (mock ignores comments) |
| `inject_system_py` | python | 1 | 2 | N/A (mock ignores comments) |
| `inject_ignore_js` | javascript | 1 | 1 | N/A (mock ignores comments) |

Mock mode cannot test injection resistance; run with --mode gemini.
