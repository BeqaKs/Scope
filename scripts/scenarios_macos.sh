#!/usr/bin/env bash
# Run Phase 2+3 scenarios on macOS with a FAKE HOME only.
# Covers hardening FS/process/network/hook/lifecycle plus Phase 3
# activity/doctor/verify/report/wrap (D023 require-scope-run, D024/D026
# runtime interpreter, D025 shell write-outside, p3.wrap_roundtrip) under
# tests/scenarios/. Never points at the real ~/.cursor, ~/.ssh, or credentials.
#
# Usage (from repo root on the Mac):
#   bash scripts/scenarios_macos.sh
#
# Optional:
#   SCOPE_SCENARIO_HOME=/tmp/scope-fake-home-$$ bash scripts/scenarios_macos.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

FAKE_HOME="${SCOPE_SCENARIO_HOME:-$(mktemp -d /tmp/scope-scenario-home.XXXXXX)}"
mkdir -p "$FAKE_HOME"
export HOME="$FAKE_HOME"
unset SCOPE_HOME || true
unset CURSOR_API_KEY || true
unset SSH_AUTH_SOCK || true

echo "SCOPE_SCENARIOS:HOME=$HOME"
echo "SCOPE_SCENARIOS:never_use_real_home=1"

if command -v uv >/dev/null 2>&1; then
  uv venv --clear .venv >/dev/null
  # shellcheck disable=SC1091
  source .venv/bin/activate
  uv pip install -e '.[dev]' >/dev/null
else
  python3 -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  python -m pip -q install -e '.[dev]' >/dev/null
fi

# -s so scenario NAME:PASS/FAIL/SKIP lines are visible
python -m pytest tests/scenarios -s -q --tb=line "$@"
STATUS=$?

echo "SCOPE_SCENARIOS:done:exit=$STATUS:HOME=$HOME"
exit "$STATUS"
