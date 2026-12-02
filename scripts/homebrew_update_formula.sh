#!/usr/bin/env bash
# Regenerate Formula/scope.rb url + sha256 from a GitHub tag tarball.
# Does NOT create tags or releases — pass an existing tag Beqa already cut.
#
# Usage:
#   bash scripts/homebrew_update_formula.sh v0.4.0
#   bash scripts/homebrew_update_formula.sh v0.4.0 /path/to/homebrew-scope/Formula/scope.rb
set -euo pipefail

TAG="${1:?usage: $0 vX.Y.Z [formula_path]}"
FORMULA="${2:-Formula/scope.rb}"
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

# Keep desc/homepage; bump implied version comment if present.
if grep -q 'v[0-9]' "$FORMULA"; then
  if sed --version >/dev/null 2>&1; then
    sed -i -E "s|v[0-9]+\\.[0-9]+\\.[0-9]+|${TAG}|g" "$FORMULA"
  else
    sed -i '' -E "s|v[0-9]+\\.[0-9]+\\.[0-9]+|${TAG}|g" "$FORMULA"
  fi
fi

echo "Updated ${FORMULA} for ${TAG} (package version ${VERSION})."
echo "Next: copy Formula/scope.rb into BeqaKs/homebrew-scope and push that tap."
