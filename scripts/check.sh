#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CACHE_TMP="$REPO_ROOT/.cache/tmp"
mkdir -p "$CACHE_TMP"
export TMPDIR="$CACHE_TMP"

BACKEND_DIR="$REPO_ROOT/backend"
FRONTEND_DIR="$REPO_ROOT/frontend"
if [ -x "$BACKEND_DIR/.venv/bin/python" ]; then
  VENV_PYTHON="$BACKEND_DIR/.venv/bin/python"
else
  VENV_PYTHON="python3"
fi

OVERALL_EXIT=0
SUMMARY_LINES=()

run_step() {
  local name="$1"
  local workdir="$2"
  shift 2

  printf '\n=== %s ===\n' "$name"
  (
    cd "$workdir" && "$@"
  )
  local exit_code=$?
  if [ "$exit_code" -ne 0 ]; then
    OVERALL_EXIT=1
    SUMMARY_LINES+=("$(printf '%-28s %-6s %s' "$name" "FAIL" "$exit_code")")
  else
    SUMMARY_LINES+=("$(printf '%-28s %-6s %s' "$name" "PASS" "0")")
  fi
}

run_step "Backend pytest" "$BACKEND_DIR" "$VENV_PYTHON" -m pytest -v
run_step "Frontend Vitest" "$FRONTEND_DIR" npm test
run_step "Frontend Lint (oxlint)" "$FRONTEND_DIR" npm run lint
run_step "Frontend Build (vite)" "$FRONTEND_DIR" npm run build

printf '\n=== Summary ===\n'
printf '%-28s %-6s %s\n' "Step" "Status" "Exit"
printf '%-28s %-6s %s\n' "----------------------------" "------" "----"
for line in "${SUMMARY_LINES[@]}"; do
  printf '%s\n' "$line"
done

if [ "$OVERALL_EXIT" -ne 0 ]; then
  printf '\nOne or more checks failed.\n'
else
  printf '\nAll checks passed.\n'
fi

exit "$OVERALL_EXIT"
