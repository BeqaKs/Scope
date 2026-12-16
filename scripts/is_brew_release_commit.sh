#!/usr/bin/env bash
# True when a commit is a genuine private-Homebrew bot bump follow-up.
#
# The publish step commits with subject exactly:
#   chore: brew <version> [brew-release]
# Match only that subject line — never a substring in the body (human merge
# commits that mention [brew-release] in the PR title must not skip).
#
# Usage:
#   bash scripts/is_brew_release_commit.sh <sha>           # exit 0 = skip
#   bash scripts/is_brew_release_commit.sh --subject <s>   # exit 0 = skip
#   bash scripts/is_brew_release_commit.sh --help
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

usage() {
  sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
}

is_brew_release_subject() {
  local subject="$1"
  # Exact bot subject from publish: "chore: brew ${VERSION} [brew-release]"
  [[ "$subject" =~ ^chore:\ brew\ [^[:space:]]+\ \[brew-release\]$ ]]
}

ensure_commit() {
  local sha="$1"
  if git cat-file -e "${sha}^{commit}" 2>/dev/null; then
    return 0
  fi
  git fetch --depth=1 origin "$sha" 2>/dev/null \
    || git fetch origin "$sha" 2>/dev/null \
    || true
  git cat-file -e "${sha}^{commit}" 2>/dev/null
}

case "${1:-}" in
  -h|--help)
    usage
    exit 0
    ;;
  --subject)
    subject="${2:?usage: $0 --subject <subject>}"
    if is_brew_release_subject "$subject"; then
      exit 0
    fi
    exit 1
    ;;
  "")
    usage >&2
    exit 2
    ;;
  *)
    sha="$1"
    if ! ensure_commit "$sha"; then
      echo "error: commit not found: ${sha}" >&2
      exit 2
    fi
    subject="$(git log -1 --pretty=%s "$sha")"
    if is_brew_release_subject "$subject"; then
      exit 0
    fi
    exit 1
    ;;
esac
