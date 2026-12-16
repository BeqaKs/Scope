#!/usr/bin/env bash
# True when changed paths warrant an automatic Homebrew cut.
#
# Release-worthy (installable / signed surface):
#   src/**  macos/**  packaging/homebrew/Formula/**  packaging/homebrew/Casks/**
#   pyproject.toml
# Docs, tests, CI, scripts, and packaging READMEs are not release-worthy — a
# plain merge of those after a stable release must not auto-cut an rc.
#
# Usage:
#   printf '%s\n' paths... | bash scripts/is_brew_release_worthy.sh   # exit 0 = worthy
#   bash scripts/is_brew_release_worthy.sh --from-commit <sha>
#   bash scripts/is_brew_release_worthy.sh --help
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

usage() {
  sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
}

is_worthy_path() {
  local path="$1"
  [[ "$path" == src/* ]] && return 0
  [[ "$path" == macos/* ]] && return 0
  [[ "$path" == packaging/homebrew/Formula/* ]] && return 0
  [[ "$path" == packaging/homebrew/Casks/* ]] && return 0
  [[ "$path" == "pyproject.toml" ]] && return 0
  return 1
}

paths_from_stdin_or_args() {
  if [[ $# -gt 0 ]]; then
    printf '%s\n' "$@"
  else
    cat
  fi
}

any_worthy() {
  local path
  while IFS= read -r path; do
    [[ -n "$path" ]] || continue
    if is_worthy_path "$path"; then
      return 0
    fi
  done
  return 1
}

case "${1:-}" in
  -h|--help)
    usage
    exit 0
    ;;
  --from-commit)
    sha="${2:?usage: $0 --from-commit <sha>}"
    if git rev-parse -q --verify "${sha}^2" >/dev/null; then
      base="${sha}^1"
    else
      base="${sha}^"
    fi
    if ! git rev-parse -q --verify "$base" >/dev/null; then
      # No parent (orphan / shallow): treat as worthy so we never silently skip.
      exit 0
    fi
    if git diff --name-only "$base" "$sha" | any_worthy; then
      exit 0
    fi
    exit 1
    ;;
  "")
    if paths_from_stdin_or_args | any_worthy; then
      exit 0
    fi
    exit 1
    ;;
  *)
    if paths_from_stdin_or_args "$@" | any_worthy; then
      exit 0
    fi
    exit 1
    ;;
esac
