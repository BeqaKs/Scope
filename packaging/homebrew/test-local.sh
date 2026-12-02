#!/usr/bin/env bash
# Local-only Homebrew smoke for packaging/homebrew.
# Creates throwaway tap beqaks/scope-local, installs, verifies, uninstalls, untaps.
# Never publishes. Never installs into /Applications or ~/Applications.
set -euo pipefail

export HOME="${HOME:-/Users/beqa}"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PKG="$ROOT/packaging/homebrew"
DIST="$PKG/dist"
APPDIR="$DIST/Applications"
TAP_USER="beqaks"
TAP_NAME="scope-local"
TAP_FULL="${TAP_USER}/${TAP_NAME}"
ZIP_SRC="$ROOT/macos/dist/ScopeBar-1.0.0rc1.zip"
VERSION="1.0.0rc1"

die() { echo "error: $*" >&2; exit 1; }

[[ -f "$ZIP_SRC" ]] || die "missing notarized zip: $ZIP_SRC (run macos/release.sh first)"
command -v brew >/dev/null || die "brew not found"

mkdir -p "$DIST" "$APPDIR"
cp -f "$ZIP_SRC" "$DIST/ScopeBar-${VERSION}.zip"
ZIP_ABS="$(cd "$DIST" && pwd)/ScopeBar-${VERSION}.zip"
ZIP_SHA="$(shasum -a 256 "$ZIP_ABS" | awk '{print $1}')"
[[ "$ZIP_SHA" == "4502ade65bf220cfd6a4e5345ce5556197e3fd636b881da5ee7a8bb86304c4c6" ]] \
  || die "zip sha256 mismatch: $ZIP_SHA"

# Lean source archive (git tree; excludes untracked build junk).
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/scope-guard-${VERSION}"
git -C "$ROOT" archive --format=tar HEAD | tar -x -C "$STAGE/scope-guard-${VERSION}"
rm -rf "$STAGE/scope-guard-${VERSION}/docs/design/cli" \
       "$STAGE/scope-guard-${VERSION}/poc" \
       "$STAGE/scope-guard-${VERSION}/packaging" \
       "$STAGE/scope-guard-${VERSION}/macos/dist" \
       "$STAGE/scope-guard-${VERSION}/macos/ScopeBar/.build" 2>/dev/null || true
SDIST="$DIST/scope-guard-${VERSION}.tar.gz"
tar -C "$STAGE" -czf "$SDIST" "scope-guard-${VERSION}"
SDIST_ABS="$(cd "$(dirname "$SDIST")" && pwd)/$(basename "$SDIST")"
SDIST_SHA="$(shasum -a 256 "$SDIST_ABS" | awk '{print $1}')"
echo "sdist sha256=${SDIST_SHA}"
echo "zip  sha256=${ZIP_SHA}"

# Cleanup any previous throwaway install.
brew uninstall --cask --force "${TAP_FULL}/scope-bar" 2>/dev/null || true
brew uninstall --force "${TAP_FULL}/scope-guard" 2>/dev/null || true
if brew tap-info "$TAP_FULL" >/dev/null 2>&1; then
  brew untap "$TAP_FULL" 2>/dev/null || true
fi

brew tap-new "$TAP_FULL" --no-git >/dev/null
brew trust "$TAP_FULL"
TAP_PATH="$(brew --repository "$TAP_FULL")"
mkdir -p "$TAP_PATH/Formula" "$TAP_PATH/Casks"
cp "$PKG/Formula/scope-guard.rb" "$TAP_PATH/Formula/scope-guard.rb"
cp "$PKG/Casks/scope-bar.rb" "$TAP_PATH/Casks/scope-bar.rb"

# Patch formula + cask to file:// artifacts (Python for reliable #{…} literals).
python3 - "$TAP_PATH" "$SDIST_ABS" "$SDIST_SHA" "$ZIP_ABS" "$TAP_FULL" <<'PY'
from pathlib import Path
import sys
tap, sdist, sdist_sha, zip_abs, tap_full = sys.argv[1:6]
formula = Path(tap) / "Formula" / "scope-guard.rb"
cask = Path(tap) / "Casks" / "scope-bar.rb"
ft = formula.read_text()
ft = ft.replace(
    'url "https://github.com/BeqaKs/Scope/archive/refs/tags/v1.0.0rc1.tar.gz"',
    f'url "file://{sdist}"',
    1,
)
ft = ft.replace(
    'sha256 "0000000000000000000000000000000000000000000000000000000000000000"',
    f'sha256 "{sdist_sha}"',
    1,
)
formula.write_text(ft)
ct = cask.read_text()
ct = ct.replace(
    'url "https://github.com/BeqaKs/Scope/releases/download/v#{version}/ScopeBar-#{version}.zip"',
    f'url "file://{zip_abs}"',
    1,
)
ct = ct.replace(
    'depends_on formula: "scope-guard"',
    f'depends_on formula: "{tap_full}/scope-guard"',
    1,
)
cask.write_text(ct)
print("patched formula+cask urls")
PY

echo "==> brew install --cask ${TAP_FULL}/scope-bar"
export HOMEBREW_NO_AUTO_UPDATE=1
export HOMEBREW_NO_INSTALL_CLEANUP=1
export HOMEBREW_CASK_OPTS="--appdir=${APPDIR}"
brew install --cask "${TAP_FULL}/scope-bar"

SCOPE_BIN="$(brew --prefix "${TAP_FULL}/scope-guard")/bin/scope"
echo "==> scope --version via ${SCOPE_BIN}"
"$SCOPE_BIN" --version
"$SCOPE_BIN" version

APP="${APPDIR}/ScopeBar.app"
[[ -d "$APP" ]] || die "ScopeBar.app missing under isolated appdir: $APPDIR"
echo "==> spctl"
spctl -a -vvv -t exec "$APP"

echo "==> brew audit (best-effort)"
brew audit --strict "${TAP_FULL}/scope-guard" 2>&1 | tee "$DIST/audit-formula.txt" || true
brew audit --strict --cask "${TAP_FULL}/scope-bar" 2>&1 | tee "$DIST/audit-cask.txt" || true

echo "==> uninstall + untap"
brew uninstall --cask --force "${TAP_FULL}/scope-bar"
brew uninstall --force "${TAP_FULL}/scope-guard" 2>/dev/null || true
# Ensure formula gone even if cask uninstall left it
brew uninstall --force "${TAP_FULL}/scope-guard" 2>/dev/null || true
brew untap "$TAP_FULL"

# Confirm we did not leave brew scope or touch user paths incorrectly.
if brew list --formula 2>/dev/null | grep -qx 'scope-guard'; then
  die "scope-guard formula still installed"
fi
if brew list --cask 2>/dev/null | grep -qx 'scope-bar'; then
  die "scope-bar cask still installed"
fi
[[ -L "$HOME/.local/bin/scope" ]] || echo "note: ~/.local/bin/scope missing (was not managed by this script)"
# Cask used isolated appdir only — must not have landed in system Applications via this test.
if [[ -d /Applications/ScopeBar.app ]]; then
  echo "note: /Applications/ScopeBar.app exists (pre-existing or manual); test used appdir=$APPDIR"
fi
if [[ -d "$HOME/Applications/ScopeBar.app" ]]; then
  echo "note: ~/Applications/ScopeBar.app exists (pre-existing or manual); test used appdir=$APPDIR"
fi
[[ -d "$APPDIR/ScopeBar.app" ]] && die "ScopeBar.app still in isolated appdir after uninstall"

echo "OK local brew smoke passed."
echo "Isolated appdir (empty after uninstall): $APPDIR"
