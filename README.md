# CodeReview Agent

**CodeReview Agent** is an agentic AI code review prototype built with FastAPI and React. An orchestrator agent coordinates deterministic static analysis tools (`ruff`, `bandit`, `eslint`, AST chunking, AST metrics) with four specialist LLM reviewers (**bug**, **security**, **performance**, **style**) and a **verifier** agent, streaming every reasoning step, tool call, warning, and finding to the UI over Server-Sent Events (SSE).

---

## Architecture

```mermaid
flowchart LR
    UI["React + Vite UI"] -- "POST /review/stream (SSE)" --> API["FastAPI Backend + ReviewGuard"]
    API --> Prep["1. Prepare (Code / Diff + MAX_CODE_CHARS)"]
    Prep --> Obs["2. Observe (metrics, chunker, ruff, bandit, eslint)"]
    Obs --> Plan["3. Plan (deterministic specialist & chunk routing)"]
    Plan --> Spec["4. Specialists (Bug, Security, Performance, Style)"]
    Spec --> Ver["5. Verifier (evidence check, decisions, gating, fix validation)"]
    Ver --> Val["6. Deterministic Validation (line bounds, sort, counts)"]
    Val -- "SSE events + final result" --> UI
```

| Component | Location | Responsibility |
| --- | --- | --- |
| Frontend UI | `frontend/src/` | `HashRouter` shell (`Dashboard`, `New Review`, `History`, saved reviews, `Settings`, `Help`); the live analysis and completed findings appear as stages in New Review. Includes the shared `ReviewProvider`, CodeMirror 6 editors, responsive finding list/detail views, command palette, and Zip/GitHub batch review. |
| API & Concurrency Guard | `backend/app/main.py`, `review_guard.py` | REST + SSE endpoints, input validation, single-flight `ReviewGuard` lock and cooldown enforcement |
| Agent Orchestrator | `backend/app/agent/` | Deterministic `plan_review`, bounded parallel specialists, `evidence.py` verification, decisions-only verifier, confidence gating & Python fix validation |
| Project Context | `backend/app/context/` | Per-file AST/JS symbol index, file role classification, import graph, and progressive prompt context (`CONTEXT_MAX_CHARS`) |
| Static Analyzers | `backend/app/tools/` | Language detection, unified diff parser, AST/block chunker, `ruff`, `bandit`, optional `eslint` and `semgrep` |
| LLM Clients | `backend/app/llm/` | `MockLLMClient` (offline deterministic mode), `GeminiLLMClient` (Google GenAI SDK), retry/backoff & key redaction |
| Storage & Reports | `backend/app/storage.py`, `reports.py`, `files/` | SQLite review history & `review_runs`/`llm_calls` telemetry, in-memory Zip extraction, SSRF-safe GitHub fetch, JSON/MD/SARIF export |

---

## Setup

### Prerequisites

- **Python 3.10+** (backend uses PEP 604 `X | Y` type unions)
- **Node.js 22.12.0+** (minimum required by `vitest` in `frontend/package-lock.json`; `vite` and `oxlint` require `^20.19.0 || >=22.12.0`)
- **Git**

### 1. Clone the Repository

```zsh
git clone <repository-url>
cd code_review_agent-main
```

### 2. Backend Setup

**macOS (`zsh`):**

```zsh
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

**Windows (`PowerShell`):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### 3. Frontend Setup

**macOS (`zsh`):**

```zsh
cd frontend
npm install
cp .env.example .env   # optional; blank uses the Vite dev proxy
```

**Windows (`PowerShell`):**

```powershell
cd frontend
npm install
Copy-Item .env.example .env   # optional; blank uses the Vite dev proxy
```

### 4. Optional ESLint Analyzer (`backend/tools/eslint`)

To enable static linting and security checks for JavaScript and TypeScript (`eslint`, `eslint-plugin-security`, `@typescript-eslint`), install the isolated tool dependencies (same commands on macOS `zsh` and Windows `PowerShell`):

```zsh
cd backend/tools/eslint
npm install
```

Supported languages: `python` (`ruff`, `bandit`), `javascript` (`eslint`), `typescript` (`eslint`), `other` (line-block chunking + LLM review), and `auto` (automatic language detection from filename and content).

If Node.js or `backend/tools/eslint/node_modules` is missing, ESLint degrades gracefully by emitting a warning event and continuing with LLM review. You can also set `SEMGREP_ENABLED=true` in `backend/.env` to enable the optional Semgrep analyzer (off by default).

> **Optional local cache note:** To keep package caches inside the project directory instead of your home folder, you can set `PIP_CACHE_DIR` / `npm_config_cache` / `TMPDIR` (or `TMP`/`TEMP` on Windows) to `.cache/` before installing.

---

## Running Both Servers

Start the backend (`http://localhost:8000`) and frontend (`http://localhost:5173`, which proxies API routes to `:8000`) in two terminals.

**macOS (`zsh`):**

```zsh
# Terminal 1 — Backend
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

```zsh
# Terminal 2 — Frontend
cd frontend
npm run dev
```

**Windows (`PowerShell`):**

```powershell
# Terminal 1 — Backend
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

```powershell
# Terminal 2 — Frontend
cd frontend
npm run dev
```

Open `http://localhost:5173` in your browser. Start a review from **New Review**; progress, trace, and findings stay in that review workspace. **History** opens saved reviews, and each completed finding view offers a **New review** action to return to the composer.

---

## Deploy on Render

The repository includes a Render Blueprint (`render.yaml`) for a React static site and a Docker-based FastAPI web service. The backend Dockerfile is `backend/Dockerfile`; it installs the Python requirements and the optional ESLint analyzer. The Docker build context is the repository root, with `.dockerignore` excluding local environments, databases, and credential files.

Create the Blueprint from the Render dashboard and provide `GEMINI_API_KEY` only as a backend secret. After Render assigns service URLs, set `FRONTEND_ORIGIN` on the backend to the frontend origin, and set `VITE_API_BASE_URL` on the frontend to the backend's public HTTPS URL, then redeploy the frontend so Vite embeds the API URL in its build. The backend health check is `/health`; configure the backend service to use the Free instance plan.

**Free-tier history limitation:** Render Free web services use an ephemeral filesystem and cannot attach persistent disks. This app's SQLite review history is therefore temporary on that plan and may be lost when the service restarts, spins down, or redeploys. Use persistent storage or migrate history to a supported managed database if reviews must survive those events. Free web services also spin down after inactivity and may take about a minute to wake. See [Render's free instance limits](https://render.com/docs/free).

**Live preview:** [CodeReview Agent](https://code-review-agent-ui-qikz.onrender.com).

---

## Running Tests & Verification

### One-Command Check Scripts

**macOS (`zsh`):**

```zsh
./scripts/check.sh
```

**Windows (`PowerShell`):**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check.ps1
```

Both scripts run the offline backend `pytest` suite, frontend `vitest` suite, `oxlint` linter, and `vite build`.

### Individual Commands

**macOS (`zsh`):**

```zsh
# Offline backend tests (mock client; skips @pytest.mark.live)
cd backend && .venv/bin/python -m pytest -q

# Live Gemini API tests (requires GEMINI_API_KEY)
cd backend && RUN_LIVE_TESTS=1 .venv/bin/python -m pytest -q -m live

# Frontend tests, lint, and build
cd frontend && npm test && npm run lint && npm run build
```

**Windows (`PowerShell`):**

```powershell
# Offline backend tests (mock client; skips @pytest.mark.live)
cd backend; .\.venv\Scripts\python.exe -m pytest -q

# Live Gemini API tests (requires GEMINI_API_KEY)
cd backend; $env:RUN_LIVE_TESTS="1"; .\.venv\Scripts\python.exe -m pytest -q -m live

# Frontend tests, lint, and build
cd frontend; npm test; npm run lint; npm run build
```

---

## Gemini API Key

### Where to Create and Configure It

1. Create an API key in **Google AI Studio**: <https://aistudio.google.com/apikey>.
2. Place the key in `backend/.env` (never committed to Git) **or** export it as an environment variable before starting the backend:
   - `backend/.env`:
     ```env
     LLM_PROVIDER=gemini
     GEMINI_API_KEY=your_key_here
     GEMINI_MODEL=gemini-3.5-flash-lite
     ```
   - Environment variable (macOS `zsh`): `export GEMINI_API_KEY="..."` and `export LLM_PROVIDER=gemini`
   - Environment variable (Windows `PowerShell`): `$env:GEMINI_API_KEY="..."` and `$env:LLM_PROVIDER="gemini"`

### Mock Mode vs. Gemini Live Mode

- **Mock mode (default, offline, no API key needed):** Set `LLM_PROVIDER=mock` and leave `GEMINI_API_KEY=` empty in `backend/.env`. `MockLLMClient` analyzes code via AST/regex so the streaming UI and tests run offline. Set `MOCK_FAIL_AGENTS=security,style` to simulate HTTP 503 failures and degraded reviews.
- **Gemini live mode:** Set `LLM_PROVIDER=gemini` and provide `GEMINI_API_KEY`. If `LLM_PROVIDER=gemini` is set with an empty `GEMINI_API_KEY`, the backend safely falls back to mock mode instead of crashing.

### Confirming Your Key Works (Without Printing It)

Run the diagnostic script (stops immediately if the key is missing and never prints the key):

```zsh
# macOS (zsh)
backend/.venv/bin/python scripts/gemini_diagnose.py
```

```powershell
# Windows (PowerShell)
backend\.venv\Scripts\python.exe scripts\gemini_diagnose.py
```

With the backend server running, you can also check safe runtime status:

```zsh
curl -s http://localhost:8000/config/status
```

Verify `"key_configured": true` and `"mock_mode": false` (the key itself is never returned or logged).

---

## Troubleshooting

| Symptom / Error | Likely Cause | Fix |
| --- | --- | --- |
| `STOP: GEMINI_API_KEY is missing` or `key_configured: false` | `GEMINI_API_KEY` is empty or unset in `backend/.env` / shell | Add `GEMINI_API_KEY` to `backend/.env` (and set `LLM_PROVIDER=gemini`) or export it in your shell |
| `401` / `403` (`API_KEY_INVALID` / unauthorized) | Invalid, revoked, or restricted Gemini API key | Generate a fresh key in Google AI Studio and update `backend/.env` |
| `429` (`RESOURCE_EXHAUSTED` / rate limit) | Free-tier requests-per-minute or quota limit hit | Lower `SPECIALIST_CONCURRENCY=1`, increase `SPECIALIST_STAGGER_SECONDS`, or wait for retry cooldown |
| `503` (`UNAVAILABLE` / high demand) | Transient Gemini capacity spike | Retries and `ReviewGuard` handle transient spikes; incomplete runs return `degraded: true` with static findings |
| Model not found (`404` / unavailable for `generateContent`) | `GEMINI_MODEL` is deprecated or unavailable for your key | Run `scripts/gemini_diagnose.py` to list available flash-tier models and update `GEMINI_MODEL` in `backend/.env` |
| Schema / malformed JSON (`LLMResponseError`) | Model returned invalid structured output for a specialist or verifier response | Re-run `scripts/gemini_diagnose.py` step `[c]` to inspect schema handling and check `GEMINI_MODEL` |
| Port in use (`8000` / `5173`) or CORS error in browser | Another process uses the port, or `FRONTEND_ORIGIN` does not match UI origin | Free the port or pass `--port`, and set `FRONTEND_ORIGIN=http://localhost:5173` in `backend/.env` |
| Missing `eslint`, `ruff`, or `bandit` warning | Analyzer binary or `backend/tools/eslint/node_modules` not installed | Install backend requirements in `.venv` (`ruff`/`bandit`) and run `npm install` in `backend/tools/eslint` |

---

## API Reference

| Method & Path | Purpose |
| --- | --- |
| `GET /health` | Returns `{"status": "ok"}` |
| `GET /config/status` | Safe runtime config (`provider`, `model`, `mock_mode`, `key_configured`, `max_code_chars`, batch limits) |
| `POST /llm/test` | Sends a small test prompt through the active LLM client |
| `POST /tools/analyze` | Runs static tools only (`ruff`, `bandit`, `chunk_code`, `get_code_metrics`) |
| `POST /review` | Runs the full agentic review and returns `ReviewResult` + `trace` |
| `POST /review/stream` | Streams live `AgentEvent` updates via SSE, ending with `event: result` |
| `POST /files/extract-zip` | Extracts and filters safe UTF-8 source files from a raw `.zip` upload in memory |
| `POST /files/fetch-github` | Fetches a public GitHub file or PR diff (`github.com` / `raw.githubusercontent.com` only) |
| `POST /review/batch/estimate` | Estimates LLM call usage and threshold warnings for selected batch files |
| `POST /review/batch/stream` | Sequentially streams multi-file batch reviews over SSE under a single `ReviewGuard` |
| `POST /reports/batch` | Generates combined `markdown`, `json`, or `sarif` batch reports |
| `GET /samples` | Lists demo samples (`buggy_app`, `sample_diff`, `clean_app`) |
| `GET /samples/{id}` | Returns sample metadata and content (with path-traversal protection) |
| `GET /reviews` | Lists saved review history (paginated, newest first, filterable) |
| `GET /reviews/{id}` | Returns full saved review (`result`, `trace`, `code` if stored) |
| `DELETE /reviews/{id}` | Deletes a single saved review |
| `DELETE /reviews?confirm=true` | Deletes all saved reviews |
| `GET / PUT /settings/history` | Reads or updates `{store_code: bool}` privacy setting |
| `GET /metrics/runs` | Lists persisted `review_runs` telemetry records (paginated) |
| `GET /metrics/runs/{run_id}` | Returns one `review_runs` record and its `llm_calls` rows |
| `GET /stats/summary` | Returns aggregate run counts, severity/category totals, avg duration, and token/retry stats |

### Review History & Privacy

Finished reviews (including degraded runs) are automatically saved to a local SQLite database (`REVIEW_DB_PATH`, defaulting to `backend/data/reviews.db`). Open the **History** page (`#/reviews`) to browse, filter, reopen (read-only at `#/reviews/:id`), or compare two reviews. Enabling **Don't store my code** in **History** or **Settings** strips source code and `fixed_code` patches from saved records; API keys are never stored. Optional `LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK`, and `CONTEXT_MAX_CHARS` env vars configure cost estimation and prompt context caps.

### Patch Export & Safe Fixes

In the **Findings** view, each finding has **Problem**, **Fix**, and **Diff** code tabs, code copy controls, wrap/font controls, and previous/next navigation. **Download patch** exports a unified `.patch` file for findings with validated `fixed_code`. **Apply safe fixes** opens an in-page preview; the editor changes only after you choose **Replace editor content** and confirm. Saved reviews are read-only.

Use **New review** in the completed findings view to return to the composer. On any page, press **Ctrl/Cmd+K** to open the command palette for navigation and theme actions.

### Parallel Specialists (`SPECIALIST_CONCURRENCY`)

Set `SPECIALIST_CONCURRENCY` (1–4, default `2`) and `SPECIALIST_STAGGER_SECONDS` (default `0.5`) in `backend/.env`. Setting `SPECIALIST_CONCURRENCY=1` runs specialists sequentially. Higher concurrency can trigger free-tier Gemini `429`/`503` rate limits; a shared semaphore and shared backoff coordinate workers.

### Batch Review (Zip Upload & GitHub PR/File Fetch)

Switch the input source toggle above the editor between **Single file**, **Zip upload**, and **GitHub URL**:

- **Zip upload (`POST /files/extract-zip`)**: Sends raw `.zip` bytes (`Content-Type: application/zip`, max `MAX_ZIP_BYTES` = 2 MB) and extracts up to `MAX_ZIP_ENTRIES` (500) entries completely in memory. Rejects encrypted, corrupt, or oversized archives, and skips symlinks, path traversal, ignored directories (`node_modules/`, `.git/`, `.venv/`, `dist/`, `build/`), binaries/NUL bytes, minified files, and compression-ratio zip bombs.
- **GitHub URL (`POST /files/fetch-github`)**: Fetches public GitHub blob/raw files and PR diffs (`github.com`, `api.github.com`, `raw.githubusercontent.com` over HTTPS only). Validates resolved DNS IPs against loopback/private/link-local/reserved ranges on every request and redirect hop (max 3 redirects), with a `GITHUB_MAX_BYTES` (1 MB) streaming cap. Set `GITHUB_FETCH_ENABLED=false` to disable (`403`).
- **Batch streaming & budget (`POST /review/batch/stream`)**: Reviews up to `MAX_FILES_PER_BATCH` (10) selected files sequentially under a single `ReviewGuard` lock with a shared `MAX_LLM_CALLS_PER_BATCH` (40) budget, `BATCH_TIMEOUT_SECONDS` (600s), and `BATCH_FILE_COOLDOWN_SECONDS` (2s) inter-file pause. Estimates over 20 LLM calls require explicit confirmation in the UI.
- **Combined Batch Results & Export**: Browse the sorted file tree (per-file trace, findings, and read-only code preview) or switch to **Batch summary** for the combined risk score, worst files, skipped/failed lists, and **Download Markdown / JSON / SARIF** via `POST /reports/batch`.

### CLI Usage (`python -m codereview`)

Run from `backend/`:

```zsh
# macOS (zsh)
.venv/bin/python -m codereview review samples/buggy_app.py --format sarif --fail-on high
```

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m codereview review samples\buggy_app.py --format sarif --fail-on high
```

Options: `--format json|md|sarif`, `--language` (default `auto`), `--mode code|diff`, `--output <file>`, `--fail-on critical|high|medium|low|none`, `--no-history`. Exit codes: `0` (ok), `1` (findings at or above `--fail-on`), `2` (usage/IO/config error). Progress and warnings go to `stderr`; the report goes to `stdout` or `--output`.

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
- **Multi-language static analysis**: `ruff` and `bandit` run on Python inputs, `eslint` (with `eslint-plugin-security` and `@typescript-eslint`) runs on JavaScript/TypeScript inputs when installed in `backend/tools/eslint`, and `semgrep` is optionally available behind `SEMGREP_ENABLED=true`. Missing analyzers degrade gracefully with a warning event.
- **Parallel specialist execution**: Specialists run in a bounded thread pool (`SPECIALIST_CONCURRENCY`, default `2`, range `1–4`) with stagger (`SPECIALIST_STAGGER_SECONDS`, default `0.5`) and shared 429/503 backoff; set `SPECIALIST_CONCURRENCY=1` for strict sequential execution.

---

## What I Would Build Next

1. **Inline PR comment publishing & GitLab support** to post verified review comments back to GitHub PRs and add GitLab MR fetching.

---

## Documentation

- [Project Plan](docs/PLAN.md)
- [Backend API & SSE Contract](docs/API.md)
- [Evaluation Report](docs/EVALUATION.md)
- [Performance & Efficiency Log](docs/PERF.md)
- [3–4 Minute Demo Script](docs/DEMO.md)
- [Feature & Endpoint Regression Checklist](docs/FEATURES.md)
- [Development Rules](docs/DEV_RULES.md)
