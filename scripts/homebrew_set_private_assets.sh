#!/usr/bin/env bash
# Point packaging/homebrew formula + cask at private GitHub Release API assets.
# Accepts either the legacy API asset URL shape or public browser download URLs
# (rewrites both to API asset URLs). Prefer homebrew_set_public_assets.sh for the
# public BeqaKs/homebrew-tap; this path is for private-repo / token downloads.
#
# Usage:
#   bash scripts/homebrew_set_private_assets.sh \
#     1.0.0rc5 \
#     <sdist_asset_id> <sdist_sha256> \
#     <zip_asset_id> <zip_sha256> \
#     [formula_path] [cask_path]
set -euo pipefail

VERSION="${1:?version}"
SDIST_ID="${2:?sdist asset id}"
SDIST_SHA="${3:?sdist sha256}"
ZIP_ID="${4:?zip asset id}"
ZIP_SHA="${5:?zip sha256}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FORMULA="${6:-$ROOT/packaging/homebrew/Formula/scope-guard.rb}"
CASK="${7:-$ROOT/packaging/homebrew/Casks/scope-bar.rb}"
REPO="${SCOPE_GITHUB_REPO:-BeqaKs/Scope}"

[[ -f "$FORMULA" ]] || { echo "error: missing $FORMULA" >&2; exit 1; }
[[ -f "$CASK" ]] || { echo "error: missing $CASK" >&2; exit 1; }
[[ "$SDIST_SHA" =~ ^[0-9a-f]{64}$ ]] || { echo "error: bad sdist sha256" >&2; exit 1; }
[[ "$ZIP_SHA" =~ ^[0-9a-f]{64}$ ]] || { echo "error: bad zip sha256" >&2; exit 1; }
[[ "$SDIST_ID" =~ ^[0-9]+$ ]] || { echo "error: bad sdist asset id" >&2; exit 1; }
[[ "$ZIP_ID" =~ ^[0-9]+$ ]] || { echo "error: bad zip asset id" >&2; exit 1; }

python3 - "$FORMULA" "$CASK" "$REPO" "$VERSION" "$SDIST_ID" "$SDIST_SHA" "$ZIP_ID" "$ZIP_SHA" <<'PY'
from pathlib import Path
import re
import sys

(
    formula_path,
    cask_path,
    repo,
    version,
    sdist_id,
    sdist_sha,
    zip_id,
    zip_sha,
) = sys.argv[1:9]

sdist_url = f"https://api.github.com/repos/{repo}/releases/assets/{sdist_id}"
zip_url = f"https://api.github.com/repos/{repo}/releases/assets/{zip_id}"

# Match legacy API asset URLs or public browser download URLs (with optional
# multiline headers: / header: preamble left intact for callers that need it).
URL_PATTERNS = (
    r'url "https://api\.github\.com/repos/[^"]+/releases/assets/\d+"',
    r'url "https://github\.com/[^"]+/releases/download/[^"]+"',
)


def patch_url(text: str, new_url: str) -> str:
    for pat in URL_PATTERNS:
        text2, n = re.subn(pat, f'url "{new_url}"', text, count=1)
        if n == 1:
            return text2
    raise SystemExit("could not patch formula/cask asset url")


formula = Path(formula_path)
ft = formula.read_text(encoding="utf-8")
ft2 = patch_url(ft, sdist_url)
ft2, n = re.subn(
    r'(?m)^(\s*)version "[^"]+"',
    f'\\1version "{version}"',
    ft2,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch formula version")
ft2, n = re.subn(
    r'(?m)^(\s*)sha256 "[0-9a-f]{64}"',
    f'\\1sha256 "{sdist_sha}"',
    ft2,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch formula sha256")
ft2 = re.sub(r"brew-v[0-9][\w.]*", f"brew-v{version}", ft2)
ft2 = re.sub(
    r"(?:getscope|scope_guard)-[0-9][\w.]*\.tar\.gz",
    f"getscope-{version}.tar.gz",
    ft2,
)
formula.write_text(ft2, encoding="utf-8")

cask = Path(cask_path)
ct = cask.read_text(encoding="utf-8")
ct2, n = re.subn(
    r'(?m)^(\s*)version "[^"]+"',
    f'\\1version "{version}"',
    ct,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch cask version")
ct2, n = re.subn(
    r'(?m)^(\s*)sha256 "[0-9a-f]{64}"',
    f'\\1sha256 "{zip_sha}"',
    ct2,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch cask sha256")
ct2 = patch_url(ct2, zip_url)
ct2 = re.sub(
    r"ScopeBar-[0-9][\w.]*\.zip",
    f"ScopeBar-{version}.zip",
    ct2,
)
ct2 = re.sub(r"brew-v[0-9][\w.]*", f"brew-v{version}", ct2)
cask.write_text(ct2, encoding="utf-8")

print(f"updated {formula_path}")
print(f"  version={version} asset={sdist_id} sha256={sdist_sha}")
print(f"updated {cask_path}")
print(f"  version={version} asset={zip_id} sha256={zip_sha}")
PY
