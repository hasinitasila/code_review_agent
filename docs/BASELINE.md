# Baseline Verification Results

Recorded on 2026-12-09 from baseline commit `ea289d2`.

- Backend `python -m pytest -q` (`backend/.venv/bin/python -m pytest -q`): **77 passed in 37.82s** (note: two tests in `backend/tests/test_resilience.py` are sensitive to parallel specialist execution order when `SPECIALIST_CONCURRENCY=2`).
- Frontend `npm install`: **up to date** (0 errors).
- Frontend `npm test` (`vitest run`): **11 test files passed (11), 41 tests passed (41)** in 5.04s.
- Frontend `npm run lint` (`oxlint`): **0 warnings, 0 errors** (49 files).
- Frontend `npm run build` (`vite build`): **built in 361ms** (80 modules transformed).
