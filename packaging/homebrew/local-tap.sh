#!/usr/bin/env bash
# Set up / refresh a PRIVATE local Homebrew tap named exactly beqaks/tap.
# No GitHub remote, no push, no brew install — Beqa installs himself.
#
# Usage:
#   bash packaging/homebrew/local-tap.sh
set -euo pipefail

export HOME="${HOME:-/Users/beqa}"
export PATH="/opt/homebrew/bin:/usr/local/bin:${PATH:-/usr/bin:/bin}"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PKG="$ROOT/packaging/homebrew"
DIST="$PKG/dist"
VERSION="1.0.0rc1"
TAP_FULL="beqaks/tap"
ZIP_SRC="$ROOT/macos/dist/ScopeBar-${VERSION}.zip"
ZIP_EXPECTED_SHA="4502ade65bf220cfd6a4e5345ce5556197e3fd636b881da5ee7a8bb86304c4c6"

die() { echo "error: $*" >&2; exit 1; }

command -v brew >/dev/null || die "brew not found"
command -v git >/dev/null || die "git not found"
[[ -f "$ZIP_SRC" ]] || die "missing notarized zip: $ZIP_SRC (run macos/release.sh first)"
[[ -f "$PKG/Formula/scope-guard.rb" ]] || die "missing formula template"
[[ -f "$PKG/Casks/scope-bar.rb" ]] || die "missing cask template"

mkdir -p "$DIST"

STAGE="$(mktemp -d)"
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT
mkdir -p "$STAGE/scope-guard-${VERSION}"
git -C "$ROOT" archive --format=tar HEAD | tar -x -C "$STAGE/scope-guard-${VERSION}"
rm -rf "$STAGE/scope-guard-${VERSION}/docs/design/cli" \
       "$STAGE/scope-guard-${VERSION}/poc" \
       "$STAGE/scope-guard-${VERSION}/packaging" \
       "$STAGE/scope-guard-${VERSION}/macos/dist" \
       "$STAGE/scope-guard-${VERSION}/macos/ScopeBar/.build" 2>/dev/null || true
SDIST="$DIST/scope-guard-${VERSION}.tar.gz"
tar -C "$STAGE" -czf "$SDIST" "scope-guard-${VERSION}"
SDIST_ABS="$(cd "$DIST" && pwd)/scope-guard-${VERSION}.tar.gz"
SDIST_SHA="$(shasum -a 256 "$SDIST_ABS" | awk '{print $1}')"

ZIP_ABS="$(cd "$(dirname "$ZIP_SRC")" && pwd)/$(basename "$ZIP_SRC")"
ZIP_SHA="$(shasum -a 256 "$ZIP_ABS" | awk '{print $1}')"
[[ "$ZIP_SHA" == "$ZIP_EXPECTED_SHA" ]] || die "zip sha256 mismatch: got $ZIP_SHA want $ZIP_EXPECTED_SHA"

echo "sdist sha256=${SDIST_SHA}"
echo "zip   sha256=${ZIP_SHA}"

# Keep existing tap if already tapped; otherwise create local-only (no git).
if brew tap-info "$TAP_FULL" >/dev/null 2>&1; then
  echo "tap exists: $TAP_FULL (updating Formula/Casks)"
else
  brew tap-new "$TAP_FULL" --no-git
fi
brew trust "$TAP_FULL" 2>/dev/null || true

TAP_PATH="$(brew --repository "$TAP_FULL")"
[[ -d "$TAP_PATH" ]] || die "tap path missing: $TAP_PATH"

# Never leave a GitHub remote on this private local tap.
if [[ -d "$TAP_PATH/.git" ]]; then
  for r in $(git -C "$TAP_PATH" remote 2>/dev/null || true); do
    echo "removing remote '$r' from local tap (must stay private)"
    git -C "$TAP_PATH" remote remove "$r" || true
  done
fi

mkdir -p "$TAP_PATH/Formula" "$TAP_PATH/Casks"
cp "$PKG/Formula/scope-guard.rb" "$TAP_PATH/Formula/scope-guard.rb"
cp "$PKG/Casks/scope-bar.rb" "$TAP_PATH/Casks/scope-bar.rb"

python3 - "$TAP_PATH" "$SDIST_ABS" "$SDIST_SHA" "$ZIP_ABS" "$ZIP_SHA" "$TAP_FULL" <<'PY'
from pathlib import Path
import re
import sys

tap, sdist, sdist_sha, zip_abs, zip_sha, tap_full = sys.argv[1:7]
formula = Path(tap) / "Formula" / "scope-guard.rb"
cask = Path(tap) / "Casks" / "scope-bar.rb"

ft = formula.read_text()
ft = ft.replace(
    'url "https://github.com/BeqaKs/Scope/archive/refs/tags/v1.0.0rc1.tar.gz"',
    f'url "file://{sdist}"',
    1,
)
ft2, n = re.subn(r'sha256 "[0-9a-f]{64}"', f'sha256 "{sdist_sha}"', ft, count=1)
if n != 1:
    raise SystemExit("could not patch formula sha256")
formula.write_text(ft2)

ct = cask.read_text()
ct = ct.replace(
    'url "https://github.com/BeqaKs/Scope/releases/download/v#{version}/ScopeBar-#{version}.zip"',
    f'url "file://{zip_abs}"',
    1,
)
# Keep a real sha256 (never :no_check) for the notarized zip.
ct = re.sub(
    r'sha256 (?::no_check|"[0-9a-f]{64}")',
    f'sha256 "{zip_sha}"',
    ct,
    count=1,
)
ct = re.sub(
    r'depends_on formula: "[^"]*scope-guard"',
    f'depends_on formula: "{tap_full}/scope-guard"',
    ct,
    count=1,
)
cask.write_text(ct)
print(f"patched tap at {tap}")
PY

echo
echo "==> brew info / fetch (no install)"
brew info "${TAP_FULL}/scope-guard" >/dev/null
brew info --cask "${TAP_FULL}/scope-bar" >/dev/null
brew fetch "${TAP_FULL}/scope-guard"
brew fetch --cask "${TAP_FULL}/scope-bar"

echo
echo "OK local tap ready: $TAP_FULL"
echo "  path: $TAP_PATH"
echo "  cask appdir: default (/Applications or ~/Applications) — not isolated"
echo
echo "Beqa install:"
echo "  brew install --cask ${TAP_FULL}/scope-bar"
echo "  # or CLI-only:"
echo "  brew install ${TAP_FULL}/scope-guard"
echo "  scope init"
echo
echo "Remove later:"
echo "  brew uninstall --cask ${TAP_FULL}/scope-bar 2>/dev/null || true"
echo "  brew uninstall ${TAP_FULL}/scope-guard 2>/dev/null || true"
echo "  brew untap ${TAP_FULL}"
