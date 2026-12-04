# CodeReview Agent — Demo Script (3–4 Minutes)

## Before You Start

1. Confirm both servers are running:
   - Backend (`http://localhost:8000`) in **Mock mode** (`LLM_PROVIDER=mock`, `MOCK_FAIL_AGENTS=` empty) or **Gemini live** (`LLM_PROVIDER=gemini` with key set).
   - Frontend (`http://localhost:5173`).
2. Have `http://localhost:5173` open at desktop width (`900px`–`1400px`) with the **Agent trace** tab active.

---

## Part 1 — Setup & Buggy Sample (~60 seconds)

- **Point out the header**:
  - Show **Backend connected** and the active mode badge (**Mock mode** or **Gemini live**).
  - Click **How it works** briefly to show the 6 stages (*Prepare → Observe → Plan → Specialists → Verifier → Validation*), then collapse it.
- **Select a sample**:
  - In **Demo sample**, choose **Buggy Order App** (`buggy_app.py`).
  - Point out the line-numbered editor, character counter against `MAX_CODE_CHARS`, and the safety footer (*code is analyzed statically as data and never executed*).
- **Run the review**:
  - Click **Run review** (or **Load demo result → Mock** if demonstrating offline).
  - *What to say*: "Instead of a single prompt to an LLM, an orchestrator first runs deterministic static tools (`get_code_metrics`, `chunk_code`, `ruff`, `bandit`), then calls a planner to decide which specialist reviewers to dispatch."

---

## Part 2 — Live Trace, Tool Calls vs. Reasoning, & Verifier (~75 seconds)

- **On the Agent trace tab**:
  - Point out `Orchestrator` running `tool_call` / `tool_result` events first, followed by `Planner` emitting a `thinking` summary and the **Execution Plan** card.
  - Watch `Bug`, `Security`, `Performance`, and `Style` specialists transition from `Waiting` → `Running` → `Done`, streaming findings live.
  - Note the `Verifier` step at the end (*"Verifier merged N duplicate(s) and dropped M false positive(s)"*).
- **Switch to the Findings tab**:
  - Show the summary strip and verifier merge note.
  - Point out combined source tags like `ruff` + `bandit` + `llm`: *"Ruff and Bandit flagged the SQL injection and hardcoded password with rule codes, and the LLM added function-specific context and concrete `Suggested fix` code—the verifier merged them into one finding."*
  - Expand **Suggested fix** on a finding and click **Copy**.
  - Click a finding's **Line** button (e.g. `Line 16`) to jump to and highlight that line in the editor.
  - Briefly click **Copy report as Markdown** or **Download JSON**.

---

## Part 3 — Honest Handling of Degraded Runs (~45 seconds)

- In the demo controls at the top right, select **Degraded (recorded)** (at `1x` or `2x` speed) and click **Load demo result**.
- *What to say*: "Real LLM APIs occasionally return HTTP 503 or rate limits. Instead of silently dropping specialists or pretending a review finished cleanly, our client retries with exponential backoff and emits live warning events."
- Expand the amber **warnings banner** at the top of **Agent trace** to show the retry attempts, and note `Security Specialist` and `Style Specialist` marked **Failed**.
- Switch to **Findings**: point out the prominent **Partial review (degraded)** banner listing `security, style`, while static analysis findings from `ruff` and `bandit` are still preserved.

---

## Part 4 — Clean Code Sanity Check (~30 seconds)

- In **Demo sample**, select **Clean User Service** (`clean_app.py`).
- Click **Run review** (in mock mode, takes ~1.5s).
- Show **0 findings**, `No issues found`, and disabled export buttons—confirming the pipeline doesn't invent noise on clean code.

---

## If Gemini Is Busy During the Live Demo

1. The backend automatically retries transient `503` / `500` / `429` / timeout errors (`LLM_MAX_RETRIES=2`, ~2s then ~4s backoff, capped at 15s) and streams amber warning events to the UI so the audience sees what is happening.
2. If retries are exhausted for some agents, the review degrades gracefully (`degraded: true`) with static findings intact rather than crashing.
3. If the live network or Gemini quota is completely unavailable during class:
   - Switch to the built-in **Load demo result** dropdown (`Mock`, `Gemini (recorded)`, or `Degraded (recorded)`)—clearly labeled **Replay (recorded)**—to demonstrate every state deterministically.

---

## Talking Points on Design Choices

- **Multi-agent split**: Separating `Orchestrator` (tools + planning), 4 category `Specialists`, and `Verifier` keeps prompts focused, prevents context overload, and lets us isolate failures per category.
- **Deterministic validation after LLM output**: LLMs can hallucinate line numbers or duplicate static warnings; Python post-validation drops out-of-range lines, sorts deterministically by severity and line, and computes exact counts in code.
- **Retry & quota guard**: Transient `503`/`429` retries use exponential backoff + jitter (respecting `429` retry-delay hints up to 15s) without burning `MAX_LLM_CALLS_PER_REVIEW`, while `ReviewGuard` enforces 1 active review + cooldown to protect free-tier quota.
- **Untrusted-code handling**: Submitted code is never imported, eval'd, or executed; static tools run against isolated temp files as AST/text, and every LLM prompt wraps code in `<<<UNTRUSTED_CODE>>>` markers with explicit prompt-injection defense instructions.
- **Honest partial results**: When any agent fails or hits budget/timeout limits, `degraded: true` and `failed_agents` propagate through SSE, the UI banner, and exported Markdown/JSON reports so incomplete reviews are never misrepresented as full passes.
