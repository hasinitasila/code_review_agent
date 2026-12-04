# Code Review Agent — Project Plan

This document outlines the 8-step build plan for the Code Review Agent prototype.

1. **Scaffold and environment check** — Verify toolchain, create repository layout, initialize backend (FastAPI) and frontend (React + Vite), connect `/health`, verify both servers, and make initial commit.
2. **Backend core: config, LLM client, mock mode** — Add structured configuration, an LLM client abstraction, and a deterministic mock mode so the system can run without external API keys.
3. **Agent tools: static analysis (ruff, bandit), code chunking, diff parsing** — Build deterministic analysis and preprocessing tools the review agents can invoke.
4. **Agent loop: orchestrator and specialist agents with structured findings** — Implement the orchestrator and specialist reviewers (bugs, security, performance, style) returning structured findings.
5. **API with live streaming of agent steps** — Expose endpoints to submit code/diffs and stream agent progress and findings in real time (SSE).
6. **Clean frontend UI** — Design the light-themed workspace with code/diff input, review controls, and structured findings display.
7. **Connect frontend to the live agent trace** — Wire the UI to the streaming API to display live agent reasoning steps, tool calls, and final findings.
8. **Polish, sample demo, tests, README, demo script** — Add automated tests, sample snippets/diffs for demonstration, updated documentation, and a presenter demo script.
