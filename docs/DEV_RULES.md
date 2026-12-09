# Development Rules

- Decide and execute. Do not present alternatives; pick the simplest option consistent with existing code and note it in PROGRESS.md.
- Read only the files you need. No whole-repo re-analysis.
- One Gemini model, from GEMINI_MODEL. No provider/model selection or comparison features. The mock provider stays for tests.
- Never read, print, cat or log .env or the API key. Check key presence only as a boolean. Never commit .env. Before every commit run `git diff --cached --name-only` and the secret-scan test.
- Default pytest must run offline with the mock client. Live Gemini tests carry @pytest.mark.live and run only when RUN_LIVE_TESTS=1.
- API/schema changes must be backward compatible: add optional fields, never remove or rename.
- No new dependencies unless the prompt allows it. Do not touch unrelated code.
- One commit per prompt (more if units are distinct), clear message. Never claim a test or commit succeeded unless you ran it.
- At the end append <=12 lines to docs/PROGRESS.md: what changed, new env vars/endpoints/schema fields, commands, known issues.
- If a step is blocked (missing key, no network), skip it, record it in PROGRESS.md, and continue.
