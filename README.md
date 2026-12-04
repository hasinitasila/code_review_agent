# CodeReview Agent

**CodeReview Agent** is an agentic AI code review prototype built with FastAPI and React. An orchestrator agent coordinates deterministic static analysis tools (`ruff`, `bandit`, AST chunking, AST metrics) with four specialist LLM reviewers (**bug**, **security**, **performance**, **style**) and a **verifier** agent, streaming every reasoning step, tool call, warning, and finding to the UI over Server-Sent Events (SSE).

---

## Architecture

```mermaid
flowchart LR
    UI["React + Vite UI"] -- "POST /review/stream (SSE)" --> API["FastAPI Backend + ReviewGuard"]
    API --> Prep["1. Prepare (Code / Diff + MAX_CODE_CHARS)"]
    Prep --> Obs["2. Observe (metrics, chunker, ruff, bandit)"]
    Obs --> Plan["3. Plan (LLM selects specialists & chunks)"]
    Plan --> Spec["4. Specialists (Bug, Security, Performance, Style)"]
    Spec --> Ver["5. Verifier (merge duplicates, drop false positives)"]
    Ver --> Val["6. Deterministic Validation (line bounds, sort, counts)"]
    Val -- "SSE events + final result" --> UI
```

```text
[React + Vite UI] <-- SSE stream -- [FastAPI + ReviewGuard]
                                          |
   1. Prepare (code / diff, char limit) --+
   2. Observe (AST metrics, chunks, ruff, bandit)
   3. Plan (LLM chooses specialists & chunks)
   4. Specialists (bug, security, performance, style; bounded get_code_metrics loop)
   5. Verifier (merge static+LLM duplicates, drop false positives, summarize)
   6. Code Validation (drop out-of-range lines, stable IDs, sort, counts, degraded flag)
```

---

## Windows Setup (All Files & Caches on D Drive)

Prerequisites: **Python 3.10+**, **Node.js 18+**, **Git**.

### 1. Backend Setup (`D:\codereview\backend`)

```powershell
New-Item -ItemType Directory -Force -Path D:\codereview\.cache\pip, D:\codereview\.cache\npm, D:\codereview\.cache\tmp | Out-Null
$env:PIP_CACHE_DIR = "D:\codereview\.cache\pip"
$env:TMP = "D:\codereview\.cache\tmp"
$env:TEMP = "D:\codereview\.cache\tmp"

cd D:\codereview\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### 2. Frontend Setup (`D:\codereview\frontend`)

```powershell
$env:npm_config_cache = "D:\codereview\.cache\npm"
$env:TMP = "D:\codereview\.cache\tmp"
$env:TEMP = "D:\codereview\.cache\tmp"

cd D:\codereview\frontend
npm install
```

---

## Mock Mode vs. Gemini Live Mode

Configuration is loaded from `backend/.env` (never committed to Git):

- **Mock mode (default, no API key needed)**:
  ```env
  LLM_PROVIDER=mock
  GEMINI_API_KEY=
  MOCK_FAIL_AGENTS=
  ```
  `MockLLMClient` analyzes code blocks statically via AST/regex with realistic line numbers and small delays so the full streaming pipeline works offline. You can also set `MOCK_FAIL_AGENTS=security,style` in mock mode to simulate HTTP 503 failures and degraded reviews.

- **Gemini live mode**:
  ```env
  LLM_PROVIDER=gemini
  GEMINI_API_KEY=your_key_here
  GEMINI_MODEL=gemini-3.5-flash-lite
  GEMINI_FALLBACK_MODEL=
  LLM_MAX_RETRIES=2
  LLM_RETRY_BASE_SECONDS=2
  ```
  If `LLM_PROVIDER=gemini` is set with an empty `GEMINI_API_KEY`, the backend safely falls back to mock mode instead of crashing.

---

## Running Both Servers

Start the backend and frontend in two PowerShell terminals:

```powershell
# Terminal 1 — Backend (http://localhost:8000)
cd D:\codereview\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

```powershell
# Terminal 2 — Frontend (http://localhost:5173, proxies API routes to :8000)
cd D:\codereview\frontend
npm run dev
```

Open `http://localhost:5173` in your browser.

### One-Command Verification

Run all backend tests (`pytest`), frontend tests (`vitest`), linting (`oxlint`), and production build (`vite build`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:\codereview\scripts\check.ps1
```

---

## API Reference

| Method & Path | Purpose |
| --- | --- |
| `GET /health` | Returns `{"status": "ok"}` |
| `GET /config/status` | Safe runtime config (`provider`, `model`, `mock_mode`, `key_configured`, `max_code_chars`) |
| `POST /llm/test` | Sends a small test prompt through the active LLM client |
| `POST /tools/analyze` | Runs static tools only (`ruff`, `bandit`, `chunk_code`, `get_code_metrics`) |
| `POST /review` | Runs the full agentic review and returns `ReviewResult` + `trace` |
| `POST /review/stream` | Streams live `AgentEvent` updates via SSE, ending with `event: result` |
| `GET /samples` | Lists demo samples (`buggy_app`, `sample_diff`, `clean_app`) |
| `GET /samples/{id}` | Returns sample metadata and content (with path-traversal protection) |

See [docs/API.md](docs/API.md) for payload schemas and `MOCK_FAIL_AGENTS` details.

---

## SSE Event Reference (`POST /review/stream`)

Each SSE frame is sent as `event: <type>` and `data: <json>`, with `: ping` heartbeat comments every 10 seconds when idle:

| Event | Agent | Meaning |
| --- | --- | --- |
| `started` | `orchestrator` | Review initialized (`mode`, `provider`, `model`) |
| `tool_call` / `tool_result` | `orchestrator` or specialist | Deterministic tool invocation and result |
| `thinking` | `planner` or specialist | Word-boundary-truncated reasoning summary |
| `plan` | `planner` | Selected specialists, chunk indices, and per-specialist reasons |
| `agent_start` / `agent_done` | specialist or `verifier` | Agent lifecycle start/completion with duration and finding count |
| `finding` | specialist | Individual unverified finding streamed while specialists run |
| `verify` | `verifier` | Count of duplicates merged and false positives dropped |
| `warning` | any | Transient retry backoff, fallback model, timeout, or agent failure |
| `done` | `orchestrator` | Final `AgentEvent` carrying `ReviewResult` |
| `result` | — | Terminal SSE event whose `data` is the full `ReviewResult` JSON |
| `error` | `orchestrator` | Runtime error emitted before closing stream cleanly |

---

## Known Limitations

- **Free-tier quota & HTTP 503s**: Free-tier Gemini keys have tight rate limits and occasional `503 UNAVAILABLE` spikes; retries/backoff and `ReviewGuard` (1 concurrent review + 3s cooldown) mitigate this, and incomplete runs are flagged `degraded: true`.
- **Python-focused static analysis**: `ruff` and `bandit` run only on Python inputs; other languages return empty static lists and rely on line-block chunking + LLM review.
- **Sequential specialist execution**: Specialists run sequentially in one review thread to respect free-tier rate limits and keep the stream deterministic, rather than in parallel.
- **Planner reason targets**: Real LLM planners occasionally emit numeric chunk targets (such as `"0"`) in `reasons`; the UI filters plan reasons strictly to `bug`, `security`, `performance`, and `style`.

---

## What I Would Build Next

1. **GitHub / GitLab PR integration** to fetch PR diffs directly and post inline review comments.
2. **Multi-language static analyzers** (such as ESLint/Semgrep) alongside Ruff and Bandit.
3. **Configurable parallel specialist execution** for paid API tiers with higher rate limits.
4. **Persistent review history** (SQLite) to compare findings across commits.

---

## Documentation

- [Project Plan](docs/PLAN.md)
- [Backend API & SSE Contract](docs/API.md)
- [3–4 Minute Demo Script](docs/DEMO.md)
