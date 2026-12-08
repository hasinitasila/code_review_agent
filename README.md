# CodeReview Agent

**CodeReview Agent** is an agentic AI code review prototype built with FastAPI and React. An orchestrator agent coordinates deterministic static analysis tools (`ruff`, `bandit`, AST chunking, AST metrics) with four specialist LLM reviewers (**bug**, **security**, **performance**, **style**) and a **verifier** agent, streaming every reasoning step, tool call, warning, and finding to the UI over Server-Sent Events (SSE).

### 3. Optional ESLint Analyzer (`backend/tools/eslint`)

To enable static linting and security checks for JavaScript and TypeScript (`eslint`, `eslint-plugin-security`, `@typescript-eslint`), install the isolated tool dependencies:

```powershell
cd backend\tools\eslint
npm install
```

Supported languages: `python` (`ruff`, `bandit`), `javascript` (`eslint`), `typescript` (`eslint`), `other` (line-block chunking + LLM review), and `auto` (automatic language detection from filename and content).

If Node.js or `backend/tools/eslint/node_modules` is missing, ESLint degrades gracefully by emitting a warning event and continuing with LLM review. You can also set `SEMGREP_ENABLED=true` in `backend/.env` to enable the optional Semgrep analyzer (off by default; Semgrep can be unreliable on native Windows).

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

### 3. Optional ESLint Analyzer (`backend/tools/eslint`)

To enable static linting and security checks for JavaScript and TypeScript (`eslint`, `eslint-plugin-security`, `@typescript-eslint`), install the isolated tool dependencies:

```powershell
cd backend\tools\eslint
npm install
```

Supported languages: `python` (`ruff`, `bandit`), `javascript` (`eslint`), `typescript` (`eslint`), `other` (line-block chunking + LLM review), and `auto` (automatic language detection from filename and content).

If Node.js or `backend/tools/eslint/node_modules` is missing, ESLint degrades gracefully by emitting a warning event and continuing with LLM review. You can also set `SEMGREP_ENABLED=true` in `backend/.env` to enable the optional Semgrep analyzer (off by default; Semgrep can be unreliable on native Windows).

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

### Review History & Privacy

Finished reviews (including degraded runs) are automatically saved to a local SQLite database (`REVIEW_DB_PATH`, defaulting to `backend/data/reviews.db`). Use the **History** button in the header to browse, filter, reopen (read-only), or compare two reviews. Enabling **Don't store my code** in the History drawer strips source code and `fixed_code` patches from saved records; API keys are never stored.

### Patch Export & Safe Fixes

In the **Findings** tab, **Download patch** exports a unified `.patch` file for findings with `fixed_code`. **Apply all safe fixes** opens an in-page preview panel (with applied/conflicting/skipped counts, a before/after diff, and an AI-fix warning) without modifying the editor until you click **Replace editor content** and confirm.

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

```powershell
.\.venv\Scripts\python.exe -m codereview review ..\backend\samples\buggy_app.py --format sarif --fail-on high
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
