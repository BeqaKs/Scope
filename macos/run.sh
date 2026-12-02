#!/usr/bin/env bash
# Build (if needed) and launch ScopeBar.app on Beqa's Mac.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
APP="${SCOPE_BAR_APP:-$ROOT/dist/ScopeBar.app}"

if [[ ! -d "$APP" ]]; then
  bash "$ROOT/build.sh"
fi

open "$APP"
