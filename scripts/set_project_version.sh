#!/usr/bin/env bash
# Set project.version in pyproject.toml (single version source of truth).
# Usage: bash scripts/set_project_version.sh 1.0.0rc5
set -euo pipefail

VERSION="${1:?usage: $0 X.Y.Z[rcN]}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYPROJECT="$ROOT/pyproject.toml"

[[ -f "$PYPROJECT" ]] || { echo "error: missing $PYPROJECT" >&2; exit 1; }

python3 - "$PYPROJECT" "$VERSION" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
version = sys.argv[2]
text = path.read_text(encoding="utf-8")
new, n = re.subn(
    r'(?m)^(version\s*=\s*")[^"]+(")',
    rf"\g<1>{version}\2",
    text,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch version in pyproject.toml")
path.write_text(new, encoding="utf-8")
print(f"pyproject.toml version → {version}")
PY
