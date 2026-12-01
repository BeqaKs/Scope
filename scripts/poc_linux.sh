#!/usr/bin/env bash
# Scope Phase 0 — Linux Landlock proof of concept.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "This script must run on Linux (found: $(uname -s))." >&2
  echo "On macOS, use: scripts/poc_macos.sh" >&2
  exit 2
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found. Install from https://docs.astral.sh/uv/ and retry." >&2
  exit 1
fi

uv venv --clear .venv
# shellcheck disable=SC1091
source .venv/bin/activate
uv pip install -e ".[dev]"

echo "=== Scope PoC (Linux / Landlock) ==="
python -m poc.runner --platform linux
