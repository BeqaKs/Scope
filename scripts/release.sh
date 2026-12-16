#!/usr/bin/env bash
# Scope Guard release orchestrator — build everything, refresh Homebrew sha256s,
# print publish steps. Default is dry-run: never tags, never uploads, never
# pushes the tap, never submits to Apple notary / PyPI.
#
# Usage:
#   bash scripts/release.sh                 # dry-run (default)
#   bash scripts/release.sh --dry-run       # explicit dry-run
#   bash scripts/release.sh --prepare       # build + update in-repo formula/cask sha256s
#   bash scripts/release.sh --publish       # REFUSED unless SCOPE_ALLOW_PUBLISH=1
#                                           # (still does not auto-tag/upload; prints checklist)
#
# See docs/RELEASING.md.
set -euo pipefail

export HOME="${HOME:?HOME must be set}"
export PATH="/opt/homebrew/bin:/usr/local/bin:${PATH:-/usr/bin:/bin}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

MODE="dry-run"
SIGN_APP=1
BUILD_PYTHON=1
RUN_BREW_AUDIT=1

die() { echo "error: $*" >&2; exit 1; }
log() { printf '==> %s\n' "$*"; }

usage() {
  cat <<'EOF'
Usage: bash scripts/release.sh [--dry-run|--prepare|--publish] [options]

Modes:
  --dry-run    Build artifacts, compute sha256s, print publish steps (default).
               Does not rewrite formula/cask files in the working tree.
  --prepare    Same builds, then update packaging/homebrew formula+cask sha256
               placeholders for the current version (still no publish).
  --publish    Requires SCOPE_ALLOW_PUBLISH=1. Still does not tag/upload/push;
               prints the exact human publish checklist and exits 0 only after
               local builds succeed. Agents must leave this unset.

Options:
  --skip-app       Skip ScopeBar sign/package
  --skip-python    Skip sdist/wheel/twine
  --skip-brew-audit  Skip brew style/audit
  -h, --help       Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) MODE="dry-run" ;;
    --prepare) MODE="prepare" ;;
    --publish) MODE="publish" ;;
    --skip-app) SIGN_APP=0 ;;
    --skip-python) BUILD_PYTHON=0 ;;
    --skip-brew-audit) RUN_BREW_AUDIT=0 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done

if [[ "$MODE" == "publish" && "${SCOPE_ALLOW_PUBLISH:-}" != "1" ]]; then
  die "refusing --publish without SCOPE_ALLOW_PUBLISH=1 (see docs/RELEASING.md)"
fi

VERSION="$(
  python3 - <<'PY'
import re
from pathlib import Path
text = Path("pyproject.toml").read_text(encoding="utf-8")
m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
if not m:
    raise SystemExit("version not found in pyproject.toml")
print(m.group(1))
PY
)"
TAG="v${VERSION}"
DIST_PY="$ROOT/dist"
FORMULA="$ROOT/packaging/homebrew/Formula/scope-guard.rb"
CASK="$ROOT/packaging/homebrew/Casks/scope-bar.rb"
MANIFEST="$ROOT/packaging/release-manifest-${VERSION}.txt"

[[ -f "$FORMULA" ]] || die "missing $FORMULA"
[[ -f "$CASK" ]] || die "missing $CASK"

log "Scope Guard release (${MODE}) version=${VERSION} tag=${TAG}"

# ---------------------------------------------------------------------------
# Python sdist + wheel
# ---------------------------------------------------------------------------
SDIST=""
WHEEL=""
SDIST_SHA=""
WHEEL_SHA=""

if [[ "$BUILD_PYTHON" -eq 1 ]]; then
  log "Python: build sdist + wheel"
  rm -rf "$DIST_PY" "$ROOT/build"
  # Dedicated packaging venv (Homebrew Python is PEP 668 externally managed;
  # the editable .venv may lack pip/build).
  PACK_VENV="$ROOT/.venv-packaging"
  if [[ ! -x "$PACK_VENV/bin/python" ]]; then
    python3 -m venv "$PACK_VENV"
  fi
  PY="$PACK_VENV/bin/python"
  "$PY" -m pip install -q --upgrade pip build twine
  "$PY" -m build
  SDIST="$(ls -1 "$DIST_PY"/scope_guard-"${VERSION}".tar.gz 2>/dev/null | head -1 || true)"
  # hatch may emit scope_guard or scope-guard depending on normalization
  if [[ -z "$SDIST" ]]; then
    SDIST="$(ls -1 "$DIST_PY"/scope-guard-"${VERSION}".tar.gz 2>/dev/null | head -1 || true)"
  fi
  WHEEL="$(ls -1 "$DIST_PY"/scope_guard-"${VERSION}"-*.whl 2>/dev/null | head -1 || true)"
  [[ -n "$SDIST" && -f "$SDIST" ]] || die "sdist missing under $DIST_PY"
  [[ -n "$WHEEL" && -f "$WHEEL" ]] || die "wheel missing under $DIST_PY"
  log "twine check"
  "$PY" -m twine check "$SDIST" "$WHEEL"
  SDIST_SHA="$(shasum -a 256 "$SDIST" | awk '{print $1}')"
  WHEEL_SHA="$(shasum -a 256 "$WHEEL" | awk '{print $1}')"

  log "smoke: install wheel into fresh venv + scope --help / doctor"
  SMOKE="$(mktemp -d)"
  FAKE_HOME="$(mktemp -d)"
  cleanup_smoke() { rm -rf "$SMOKE" "$FAKE_HOME"; }
  trap cleanup_smoke EXIT
  python3 -m venv "$SMOKE/venv"
  "$SMOKE/venv/bin/pip" install -q --upgrade pip
  "$SMOKE/venv/bin/pip" install -q "$WHEEL"
  "$SMOKE/venv/bin/scope" --help >/dev/null
  "$SMOKE/venv/bin/scope" --version | tee /dev/stderr | grep -qx "$VERSION"
  HOME="$FAKE_HOME" "$SMOKE/venv/bin/scope" doctor >/dev/null
  cleanup_smoke
  trap - EXIT
fi

# ---------------------------------------------------------------------------
# ScopeBar sign-only (never notarize from this orchestrator)
# ---------------------------------------------------------------------------
APP_ZIP=""
APP_DMG=""
APP_ZIP_SHA=""
APP_DMG_SHA=""

if [[ "$SIGN_APP" -eq 1 ]]; then
  if [[ "$(uname -s)" != "Darwin" ]]; then
    log "skip ScopeBar (not macOS)"
  else
    log "ScopeBar: release build + Developer ID sign (no notary submit)"
    bash "$ROOT/macos/release.sh" --sign-only
    APP_ZIP="$ROOT/macos/dist/ScopeBar-${VERSION}.zip"
    APP_DMG="$ROOT/macos/dist/ScopeBar-${VERSION}.dmg"
    [[ -f "$APP_ZIP" ]] || die "missing $APP_ZIP"
    [[ -f "$APP_DMG" ]] || die "missing $APP_DMG"
    APP_ZIP_SHA="$(shasum -a 256 "$APP_ZIP" | awk '{print $1}')"
    APP_DMG_SHA="$(shasum -a 256 "$APP_DMG" | awk '{print $1}')"
  fi
fi

# ---------------------------------------------------------------------------
# Update Homebrew placeholders (prepare mode) / print sha steps
# ---------------------------------------------------------------------------
update_homebrew_sha() {
  local zip_sha="$1"
  python3 - "$FORMULA" "$CASK" "$VERSION" "$zip_sha" <<'PY'
from pathlib import Path
import re
import sys

formula_path, cask_path, version, zip_sha = sys.argv[1:5]
tag = f"v{version}"

# Formula: keep GitHub tag tarball URL; sha256 stays placeholder until Beqa
# cuts the tag (scripts/homebrew_update_formula.sh). Document only.
formula = Path(formula_path)
ft = formula.read_text(encoding="utf-8")
# Ensure URL targets this version tag.
ft2, n = re.subn(
    r'url "https://github.com/BeqaKs/Scope/archive/refs/tags/v[^"]+"',
    f'url "https://github.com/BeqaKs/Scope/archive/refs/tags/{tag}.tar.gz"',
    ft,
    count=1,
)
if n != 1:
    raise SystemExit("could not patch formula url")
# Leave zero sha256 until real tag tarball exists (documented).
if "sha256 \"0000000000000000000000000000000000000000000000000000000000000000\"" not in ft2:
    ft2, n = re.subn(
        r'(?m)^(\s*)sha256 "[0-9a-f]{64}"',
        r'\1sha256 "0000000000000000000000000000000000000000000000000000000000000000"',
        ft2,
        count=1,
    )
    if n != 1:
        raise SystemExit("could not reset formula sha256 placeholder")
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
cask.write_text(ct2, encoding="utf-8")
print(f"updated {formula_path} url → {tag} (sha256 placeholder until tag)")
print(f"updated {cask_path} version={version} sha256={zip_sha}")
PY
}

if [[ -n "$APP_ZIP_SHA" ]]; then
  if [[ "$MODE" == "prepare" || "$MODE" == "publish" ]]; then
    log "Homebrew: update cask sha256 for ScopeBar zip"
    update_homebrew_sha "$APP_ZIP_SHA"
  else
    log "Homebrew: dry-run would set cask sha256=${APP_ZIP_SHA}"
  fi
fi

# ---------------------------------------------------------------------------
# brew style / audit against in-repo files via throwaway tap (optional)
# ---------------------------------------------------------------------------
if [[ "$RUN_BREW_AUDIT" -eq 1 ]]; then
  if ! command -v brew >/dev/null 2>&1; then
    log "skip brew audit (brew not found)"
  else
    log "brew style + audit --strict --new (throwaway tap; no install)"
    TAP_USER="beqaks"
    TAP_NAME="scope-release-audit"
    TAP_FULL="${TAP_USER}/${TAP_NAME}"
    # Clean previous throwaway if present.
    brew uninstall --cask --force "${TAP_FULL}/scope-bar" 2>/dev/null || true
    brew uninstall --force "${TAP_FULL}/scope-guard" 2>/dev/null || true
    if brew tap-info "$TAP_FULL" >/dev/null 2>&1; then
      brew untap "$TAP_FULL" 2>/dev/null || true
    fi
    brew tap-new "$TAP_FULL" --no-git >/dev/null
    brew trust "$TAP_FULL" >/dev/null 2>&1 || true
    TAP_PATH="$(brew --repository "$TAP_FULL")"
    mkdir -p "$TAP_PATH/Formula" "$TAP_PATH/Casks"
    cp "$FORMULA" "$TAP_PATH/Formula/scope-guard.rb"
    cp "$CASK" "$TAP_PATH/Casks/scope-bar.rb"
    # Audit expects a real sha256 length; keep cask sha if we have one, else leave.
    set +e
    brew style "${TAP_FULL}/scope-guard" "${TAP_FULL}/scope-bar" | tee "$ROOT/packaging/homebrew/dist/style.txt"
    STYLE_RC=${PIPESTATUS[0]}
    brew audit --strict --new "${TAP_FULL}/scope-guard" 2>&1 | tee "$ROOT/packaging/homebrew/dist/audit-formula.txt"
    AUDIT_F_RC=${PIPESTATUS[0]}
    brew audit --strict --new --cask "${TAP_FULL}/scope-bar" 2>&1 | tee "$ROOT/packaging/homebrew/dist/audit-cask.txt"
    AUDIT_C_RC=${PIPESTATUS[0]}
    set -e
    brew untap "$TAP_FULL" 2>/dev/null || true
    if [[ $STYLE_RC -ne 0 || $AUDIT_F_RC -ne 0 || $AUDIT_C_RC -ne 0 ]]; then
      echo "warning: brew style/audit reported issues (see packaging/homebrew/dist/)" >&2
    else
      log "brew style + audit clean"
    fi
  fi
fi

# ---------------------------------------------------------------------------
# Manifest + publish checklist
# ---------------------------------------------------------------------------
{
  echo "version=${VERSION}"
  echo "tag=${TAG}"
  echo "mode=${MODE}"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  if [[ -n "$SDIST" ]]; then
    echo "sdist=$(basename "$SDIST") sha256=${SDIST_SHA} bytes=$(wc -c <"$SDIST" | tr -d ' ')"
  fi
  if [[ -n "$WHEEL" ]]; then
    echo "wheel=$(basename "$WHEEL") sha256=${WHEEL_SHA} bytes=$(wc -c <"$WHEEL" | tr -d ' ')"
  fi
  if [[ -n "$APP_ZIP" ]]; then
    echo "app_zip=$(basename "$APP_ZIP") sha256=${APP_ZIP_SHA} bytes=$(wc -c <"$APP_ZIP" | tr -d ' ')"
  fi
  if [[ -n "$APP_DMG" ]]; then
    echo "app_dmg=$(basename "$APP_DMG") sha256=${APP_DMG_SHA} bytes=$(wc -c <"$APP_DMG" | tr -d ' ')"
  fi
} | tee "$MANIFEST"

cat <<EOF

=== publish checklist (human only; this script does not publish) ===
1. Confirm CI green on main (ruff + pytest ubuntu/macos + packaging).
2. Cut tag ${TAG} on BeqaKs/Scope (creates GitHub Release optionally).
3. Attach macos/dist/ScopeBar-${VERSION}.zip to the GitHub Release
   (cask URL: .../releases/download/${TAG}/ScopeBar-${VERSION}.zip).
4. Refresh formula tarball sha256 after the tag exists:
     bash scripts/homebrew_update_formula.sh ${TAG} packaging/homebrew/Formula/scope-guard.rb
5. Notarize ScopeBar when ready for Gatekeeper-clean downloads:
     bash macos/release.sh --notarize
   then re-attach the stapled zip and update cask sha256.
6. Copy packaging/homebrew/Formula + Casks into BeqaKs/homebrew-tap and push
   that public tap (automated via private-homebrew-release.yml).
7. Tag push ${TAG} triggers .github/workflows/release.yml → TestPyPI (rc) or PyPI.
8. Smoke: brew install --cask beqaks/tap/scope-bar && scope init && scope doctor

Dry-run/prepare never: git tag, gh release, tap push, PyPI upload, notary submit.
Manifest: ${MANIFEST}
EOF

if [[ "$MODE" == "dry-run" ]]; then
  log "dry-run complete (no publish, formula/cask files unchanged unless noted)"
elif [[ "$MODE" == "prepare" ]]; then
  log "prepare complete (in-repo Homebrew files updated; still no publish)"
else
  log "publish mode: local prepare done — execute the checklist above manually"
fi
