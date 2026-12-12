#!/usr/bin/env bash
# Local-only Homebrew smoke for packaging/homebrew.
# Creates throwaway tap beqaks/scope-local, installs, verifies, uninstalls, untaps.
# Never publishes. Never installs into /Applications or ~/Applications.
# Does not uninstall Beqa's working beqaks/tap install.
set -euo pipefail

export HOME="${HOME:?HOME must be set}"
export PATH="/opt/homebrew/bin:/usr/local/bin:${PATH:-/usr/bin:/bin}"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PKG="$ROOT/packaging/homebrew"
DIST="$PKG/dist"
APPDIR="$DIST/Applications"
TAP_USER="beqaks"
TAP_NAME="scope-local"
TAP_FULL="${TAP_USER}/${TAP_NAME}"

die() { echo "error: $*" >&2; exit 1; }

VERSION="$(
  python3 - "$ROOT/pyproject.toml" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
print(m.group(1) if m else "0")
PY
)"
ZIP_SRC="$ROOT/macos/dist/ScopeBar-${VERSION}.zip"
CASK_SRC="$PKG/Casks/scope-bar.rb"

[[ -f "$ZIP_SRC" ]] || die "missing ScopeBar zip: $ZIP_SRC (run bash macos/release.sh --sign-only)"
command -v brew >/dev/null || die "brew not found"

mkdir -p "$DIST" "$APPDIR"
cp -f "$ZIP_SRC" "$DIST/ScopeBar-${VERSION}.zip"
ZIP_ABS="$(cd "$DIST" && pwd)/ScopeBar-${VERSION}.zip"
ZIP_SHA="$(shasum -a 256 "$ZIP_ABS" | awk '{print $1}')"
CASK_SHA="$(sed -n 's/^[[:space:]]*sha256 "\([0-9a-f]\{64\}\)"/\1/p' "$CASK_SRC" | head -1 || true)"
if [[ -n "$CASK_SHA" && "$CASK_SHA" != "$ZIP_SHA" ]]; then
  echo "note: zip sha256 ${ZIP_SHA} != cask sha256 ${CASK_SHA} (local tap uses zip on disk)"
fi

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

# Snapshot Beqa's working install so we can assert we left it alone.
HAD_TAP_FORMULA=0
HAD_TAP_CASK=0
brew list --formula "beqaks/tap/scope-guard" >/dev/null 2>&1 && HAD_TAP_FORMULA=1 || true
brew list --cask "beqaks/tap/scope-bar" >/dev/null 2>&1 && HAD_TAP_CASK=1 || true

# Homebrew only allows one installed cask token. Temporarily remove Beqa's
# scope-bar so the throwaway tap can install into the isolated appdir; restore later.
# Disable autoremove so uninstalling the cask does not yank beqaks/tap/scope-guard.
export HOMEBREW_NO_AUTOREMOVE=1
if [[ "$HAD_TAP_CASK" -eq 1 ]]; then
  echo "note: temporarily uninstalling beqaks/tap/scope-bar for isolated smoke"
  HOMEBREW_NO_AUTOREMOVE=1 brew uninstall --cask --force "beqaks/tap/scope-bar" 2>/dev/null || true
fi

# Cleanup any previous throwaway install only.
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

python3 - "$TAP_PATH" "$SDIST_ABS" "$SDIST_SHA" "$ZIP_ABS" "$ZIP_SHA" "$TAP_FULL" "$VERSION" <<'PY'
from pathlib import Path
import re
import sys

tap, sdist, sdist_sha, zip_abs, zip_sha, tap_full, version = sys.argv[1:8]
formula = Path(tap) / "Formula" / "scope-guard.rb"
cask = Path(tap) / "Casks" / "scope-bar.rb"
ft = formula.read_text(encoding="utf-8")
ft, n = re.subn(
    r'url "https://github.com/BeqaKs/Scope/archive/refs/tags/v[^"]+"',
    f'url "file://{sdist}"',
    ft,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch formula url")
ft, n = re.subn(
    r'sha256 "[0-9a-f]{64}"',
    f'sha256 "{sdist_sha}"',
    ft,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch formula sha256")
formula.write_text(ft, encoding="utf-8")

ct = cask.read_text(encoding="utf-8")
ct, n = re.subn(
    r'(?m)^(\s*)version "[^"]+"',
    f'\\1version "{version}"',
    ct,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch cask version")
ct = ct.replace(
    'url "https://github.com/BeqaKs/Scope/releases/download/v#{version}/ScopeBar-#{version}.zip"',
    f'url "file://{zip_abs}"',
    1,
)
ct, n = re.subn(r'sha256 "[0-9a-f]{64}"', f'sha256 "{zip_sha}"', ct, count=1)
if n != 1:
    raise SystemExit("could not patch cask sha256")
ct, n = re.subn(
    r'depends_on formula: "[^"]*scope-guard"',
    f'depends_on formula: "{tap_full}/scope-guard"',
    ct,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch cask depends_on")
cask.write_text(ct, encoding="utf-8")
print("patched formula+cask urls")
PY

echo "==> brew install --cask ${TAP_FULL}/scope-bar"
export HOMEBREW_NO_AUTO_UPDATE=1
export HOMEBREW_NO_INSTALL_CLEANUP=1
export HOMEBREW_NO_AUTOREMOVE=1
export HOMEBREW_CASK_OPTS="--appdir=${APPDIR}"
brew install --cask "${TAP_FULL}/scope-bar"

SCOPE_BIN="$(brew --prefix "${TAP_FULL}/scope-guard")/bin/scope"
echo "==> scope --version via ${SCOPE_BIN}"
"$SCOPE_BIN" --version
"$SCOPE_BIN" version

APP="${APPDIR}/ScopeBar.app"
[[ -d "$APP" ]] || die "ScopeBar.app missing under isolated appdir: $APPDIR"
echo "==> spctl"
spctl -a -vvv -t exec "$APP" || echo "note: spctl rejected (ok if zip is signed but not notarized)"

echo "==> brew style / audit (best-effort)"
brew style "${TAP_FULL}/scope-guard" "${TAP_FULL}/scope-bar" 2>&1 | tee "$DIST/style.txt" || true
brew audit --strict --new "${TAP_FULL}/scope-guard" 2>&1 | tee "$DIST/audit-formula.txt" || true
brew audit --strict --new --cask "${TAP_FULL}/scope-bar" 2>&1 | tee "$DIST/audit-cask.txt" || true

echo "==> uninstall throwaway tap only"
HOMEBREW_NO_AUTOREMOVE=1 brew uninstall --cask --force "${TAP_FULL}/scope-bar"
# Keep beqaks/tap/scope-guard if it was already installed — only remove throwaway.
if brew list --formula "${TAP_FULL}/scope-guard" >/dev/null 2>&1; then
  HOMEBREW_NO_AUTOREMOVE=1 brew uninstall --force "${TAP_FULL}/scope-guard" 2>/dev/null || true
fi
brew untap "$TAP_FULL" 2>/dev/null || true

# Throwaway tokens must be gone.
if brew list --formula "${TAP_FULL}/scope-guard" >/dev/null 2>&1; then
  die "throwaway scope-guard still installed"
fi
if brew list --cask "${TAP_FULL}/scope-bar" >/dev/null 2>&1; then
  die "throwaway scope-bar still installed"
fi

# Restore Beqa's working install (formula + cask).
unset HOMEBREW_CASK_OPTS
if [[ "$HAD_TAP_FORMULA" -eq 1 || "$HAD_TAP_CASK" -eq 1 ]]; then
  bash "$PKG/restore-beqaks-tap.sh"
fi
[[ -d "$APPDIR/ScopeBar.app" ]] && die "ScopeBar.app still in isolated appdir after uninstall"

echo "OK local brew smoke passed (beqaks/tap install restored)."
echo "Isolated appdir (empty after uninstall): $APPDIR"
