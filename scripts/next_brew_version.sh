#!/usr/bin/env bash
# Compute the next private Homebrew prerelease version from existing brew-v* tags.
# Scheme: 1.0.0rcN (stays below public 1.0.0; Homebrew treats rc5 > rc4).
#
# Usage:
#   bash scripts/next_brew_version.sh           # prints VERSION
#   bash scripts/next_brew_version.sh --tag      # prints brew-vVERSION
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

MODE="version"
if [[ "${1:-}" == "--tag" ]]; then
  MODE="tag"
fi

# Prefer remote tags so local clones without fetch still work in CI.
mapfile -t TAGS < <(
  {
    git tag -l 'brew-v1.0.0rc*' 2>/dev/null || true
    git ls-remote --tags origin 'brew-v1.0.0rc*' 2>/dev/null \
      | awk '{print $2}' | sed 's#refs/tags/##' | sed 's#\^{}##' || true
  } | sort -u
)

MAX_N=0
for t in "${TAGS[@]:-}"; do
  [[ -n "$t" ]] || continue
  if [[ "$t" =~ ^brew-v1\.0\.0rc([0-9]+)$ ]]; then
    n="${BASH_REMATCH[1]}"
    if (( n > MAX_N )); then
      MAX_N=$n
    fi
  fi
done

NEXT=$((MAX_N + 1))
VERSION="1.0.0rc${NEXT}"
TAG="brew-v${VERSION}"

if [[ "$MODE" == "tag" ]]; then
  printf '%s\n' "$TAG"
else
  printf '%s\n' "$VERSION"
fi
