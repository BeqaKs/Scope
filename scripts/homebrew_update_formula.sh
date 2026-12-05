#!/usr/bin/env bash
# Regenerate Formula/scope-guard.rb url + sha256 from a GitHub tag tarball.
# Does NOT create tags or releases — pass an existing tag Beqa already cut.
# Does NOT push to BeqaKs/homebrew-tap — Beqa copies/pushes the formula.
#
# Usage:
#   bash scripts/homebrew_update_formula.sh brew-v1.0.0rc3
#   bash scripts/homebrew_update_formula.sh v1.0.0 /path/to/homebrew-tap/Formula/scope-guard.rb
set -euo pipefail

TAG="${1:?usage: $0 vX.Y.Z[rcN] [formula_path]}"
FORMULA="${2:-Formula/scope-guard.rb}"
REPO="${SCOPE_GITHUB_REPO:-BeqaKs/Scope}"
URL="https://github.com/${REPO}/archive/refs/tags/${TAG}.tar.gz"
VERSION="${TAG#v}"

echo "Fetching ${URL}"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
curl -fsSL "$URL" -o "$TMP"
SHA="$(shasum -a 256 "$TMP" | awk '{print $1}')"
echo "sha256=${SHA}"

if [[ ! -f "$FORMULA" ]]; then
  echo "error: formula not found: $FORMULA" >&2
  exit 1
fi

# Portable-ish in-place edit (macOS BSD sed + GNU sed).
replace() {
  local key="$1" value="$2"
  if sed --version >/dev/null 2>&1; then
    sed -i -E "s|^(  ${key} ).*|\\1\"${value}\"|" "$FORMULA"
  else
    sed -i '' -E "s|^(  ${key} ).*|\\1\"${value}\"|" "$FORMULA"
  fi
}

replace url "$URL"
replace sha256 "$SHA"

# Refresh tag strings in comments / example urls (PEP 440 rc tags included).
if sed --version >/dev/null 2>&1; then
  sed -i -E "s|v[0-9]+\\.[0-9]+\\.[0-9]+(rc[0-9]+)?|${TAG}|g" "$FORMULA"
else
  sed -i '' -E "s|v[0-9]+\\.[0-9]+\\.[0-9]+(rc[0-9]+)?|${TAG}|g" "$FORMULA"
fi

echo "Updated ${FORMULA} for ${TAG} (package version ${VERSION})."
echo "Next (Beqa only): copy into BeqaKs/homebrew-tap and push that tap when ready."
echo "  Install line: brew install beqaks/tap/scope-guard"
