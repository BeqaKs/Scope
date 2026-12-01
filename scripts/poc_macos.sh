#!/usr/bin/env bash
# Scope Phase 0 — macOS proof of concept (one command).
# NOT YET VERIFIED ON macOS until you run this on a Mac.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This script must run on macOS (found: $(uname -s))." >&2
  echo "On Linux, use: scripts/poc_linux.sh" >&2
  exit 2
fi

if ! command -v sandbox-exec >/dev/null 2>&1; then
  echo "sandbox-exec not found. Seatbelt PoC cannot run." >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found. Install from https://docs.astral.sh/uv/ and retry." >&2
  exit 1
fi

uv venv --clear .venv
# shellcheck disable=SC1091
source .venv/bin/activate
uv pip install -e ".[dev]"

echo "=== Scope PoC (macOS / Seatbelt) ==="
echo "Expected:"
echo "  allow_workspace_write:PASS:..."
echo "  deny_ssh_read:PASS:blocked"
echo "  deny_outside_write:PASS:blocked"
echo "All macOS outcomes were NOT YET VERIFIED until this local run."
echo "===================================="

python -m poc.runner --platform macos
