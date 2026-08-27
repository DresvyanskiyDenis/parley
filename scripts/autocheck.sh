#!/usr/bin/env bash
# Consolidated autonomous verifier for Stenopad Web. Runs the layered check
# stack an agent uses in a fix loop and prints one PASS/FAIL summary with log
# paths.
#
#   ./scripts/autocheck.sh            lint + unit + sidecar pipeline (default)
#   ./scripts/autocheck.sh --quick    lint + unit only (fast, no models)
#   ./scripts/autocheck.sh --no-lint  skip the lint/type layer
#
# Exit code is non-zero if any step failed. Per-step output: build/autocheck/<step>.log
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
LOG_DIR="build/autocheck"
mkdir -p "$LOG_DIR"

QUICK=0; LINT=1
for arg in "$@"; do
  case "$arg" in
    --quick) QUICK=1 ;;
    --no-lint) LINT=0 ;;
    *) echo "unknown arg: $arg" >&2; exit 64 ;;
  esac
done

declare -a NAMES STATUS SECS
FAILED=0

# step <name> <command...>
step() {
  local name="$1"; shift
  local log="$LOG_DIR/$name.log"
  printf '\n\033[1m▶ %s\033[0m\n' "$name"
  local start; start=$(date +%s)
  if "$@" >"$log" 2>&1; then
    local s=$(( $(date +%s) - start ))
    printf '  \033[32m✓ pass\033[0m (%ss)\n' "$s"
    NAMES+=("$name"); STATUS+=("pass"); SECS+=("$s")
  else
    local rc=$?; local s=$(( $(date +%s) - start ))
    printf '  \033[31m✗ FAIL\033[0m rc=%s (%ss)  → %s\n' "$rc" "$s" "$log"
    tail -n 25 "$log" | sed 's/^/    /'
    NAMES+=("$name"); STATUS+=("FAIL"); SECS+=("$s"); FAILED=1
  fi
}

in_web() { ( cd web && "$@" ); }

# ── Layer 0: lint + types ────────────────────────────────────────────────
if [ "$LINT" = 1 ]; then
  step ruff        uv run ruff check .
  step black       uv run black --check .
  step mypy        uv run mypy src
  step tsc         in_web pnpm exec tsc --noEmit
fi

# ── Layer 1: unit tests (fast, deterministic) ────────────────────────────
step pytest-unit   uv run pytest tests/unit tests/integration -q
step vitest        in_web pnpm test

# ── Layer 2: sidecar pipeline E2E (headless, needs the venv sidecar) ──────
if [ "$QUICK" = 0 ]; then
  step sidecar-e2e uv run python tests/e2e/test_sidecar_pipeline.py
fi

# ── Summary ──────────────────────────────────────────────────────────────
printf '\n\033[1m═══ autocheck summary ═══\033[0m\n'
for i in "${!NAMES[@]}"; do
  if [ "${STATUS[$i]}" = pass ]; then c='\033[32m'; else c='\033[31m'; fi
  printf '  %b%-6s\033[0m %-14s %ss\n' "$c" "${STATUS[$i]}" "${NAMES[$i]}" "${SECS[$i]}"
done
if [ "$FAILED" = 0 ]; then
  printf '\033[32m✓ all green\033[0m\n'
else
  printf '\033[31m✗ failures above — logs in %s/\033[0m\n' "$LOG_DIR"
fi
exit "$FAILED"
