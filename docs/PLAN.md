# Code Review Agent — Project Plan

This document outlines the build plan for the Code Review Agent prototype.

1. **Scaffold and environment check** — Verify toolchain, create repository layout, initialize backend (FastAPI) and frontend (React + Vite), connect `/health`, verify both servers, and make initial commit.
2. **Backend core: config, LLM client, mock mode** — Add structured configuration, an LLM client abstraction, and a deterministic mock mode so the system can run without external API keys.
3. **Agent tools: static analysis (ruff, bandit), code chunking, diff parsing** — Build deterministic analysis and preprocessing tools the review agents can invoke.
4. **Agent loop: orchestrator and specialist agents with structured findings** — Implement the orchestrator and specialist reviewers (bugs, security, performance, style) returning structured findings.
5. **API with live streaming of agent steps** — Expose endpoints to submit code/diffs and stream agent progress and findings in real time (SSE).
6. **Clean frontend UI** — Design the light-themed workspace with code/diff input, review controls, and structured findings display.
7. **Connect frontend to the live agent trace** — Wire the UI to the streaming API to display live agent reasoning steps, tool calls, and final findings.
8. **Polish, sample demo, tests, README, demo script** — Add automated tests, sample snippets/diffs for demonstration, updated documentation, and a presenter demo script.
9. **Design tokens, light/dark theme, and frontend refactor** — Introduce CSS design tokens, flash-free light/dark theming, per-component stylesheets, redesigned header with theme/help controls, WCAG AA severity colors, and extracted hooks/helpers.
10. **CodeMirror 6 editor, risk dashboard, and diff fixes** — Replace the textarea with lazy-loaded CodeMirror 6, severity gutter markers, resizable split, SVG severity donut + 0–100 risk score, grouping/sorting, and before/after fix diffs.
11. **SQLite review history, comparison, and privacy controls** — Persist finished reviews in SQLite (`REVIEW_DB_PATH`), add history/settings endpoints, accessible History drawer, read-only replay, two-review comparison, and code-stripping privacy mode.
12. **Multi-language static analyzers & language detection** — Add automatic language detection, pluggable `Analyzer` registry, isolated ESLint (JS/TS + security), optional Semgrep, generalized JS/TS chunking & metrics, and JS/TS samples.
13. **Accuracy evaluation suite** — Labeled Python/JS dataset, prompt-injection test set, `evals/run_eval.py`, and committed mock baseline.
14a. **Patch export, parallel specialists, CLI & SARIF** — Add unified `.patch` export & safe-fix preview, bounded parallel specialists with atomic budget/backoff, `reports.py` (Markdown + SARIF 2.1.0), and `python -m codereview` CLI.
14b. **Batch backend: safe Zip upload, GitHub PR/file fetch, batch SSE & combined reports** — In-memory Zip extraction, SSRF-hardened GitHub fetch, sequential `POST /review/batch/stream` under single `ReviewGuard` + shared LLM budget, and `POST /reports/batch` (Markdown/JSON/SARIF).
14c. **Batch frontend: multi-file input, live batch trace & combined summary** — `Single file` / `Zip upload` / `GitHub URL` mode switcher, file picker + LLM estimate confirmation, sorted batch file tree, combined risk dashboard, and combined report export.
15. **Telemetry, deterministic planner, grounded verification, project context, and routed UI** — Added `review_runs`/`llm_calls` SQLite telemetry, deterministic `plan_review`, `evidence.py` + decisions-only verifier + Python fix validation, symbol/project context injection, `FindingTag` filtering, `HashRouter` multi-page UI, and split `FindingsTab` components.
16. **Integrated review workspace and finding-detail polish** — Kept compose, live analysis, trace, and completed findings in the New Review flow; made `/review/live` a compatibility redirect; refined saved-review navigation; added a responsive single-page finding detail with Problem/Fix/Diff editors, validated-fix preview, keyboard navigation, and a New review return action.
