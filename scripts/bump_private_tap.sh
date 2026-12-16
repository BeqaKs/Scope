#!/usr/bin/env bash
# Copy packaging/homebrew formula + cask into BeqaKs/homebrew-tap and push.
# Auth (first match):
#   1. HOMEBREW_TAP_TOKEN env (fine-grained PAT: contents:write on homebrew-tap)
#   2. On self-hosted runners: host `gh auth token` with GITHUB_TOKEN/GH_TOKEN unset
#      so the workflow token does not shadow Beqa's local gh login.
#
# Usage:
#   bash scripts/bump_private_tap.sh
#   bash scripts/bump_private_tap.sh /path/to/Formula/scope-guard.rb /path/to/Casks/scope-bar.rb
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FORMULA="${1:-$ROOT/packaging/homebrew/Formula/scope-guard.rb}"
CASK="${2:-$ROOT/packaging/homebrew/Casks/scope-bar.rb}"
TAP_REPO="${HOMEBREW_TAP_REPO:-BeqaKs/homebrew-tap}"
AUTHOR_NAME="${GIT_AUTHOR_NAME:-Beqa}"
AUTHOR_EMAIL="${GIT_AUTHOR_EMAIL:-91750923+BeqaKs@users.noreply.github.com}"

[[ -f "$FORMULA" ]] || { echo "error: missing $FORMULA" >&2; exit 1; }
[[ -f "$CASK" ]] || { echo "error: missing $CASK" >&2; exit 1; }

resolve_token() {
  if [[ -n "${HOMEBREW_TAP_TOKEN:-}" ]]; then
    printf '%s' "$HOMEBREW_TAP_TOKEN"
    return 0
  fi
  if command -v gh >/dev/null 2>&1; then
    # Drop Actions token so host keyring / hosts.yml credentials are used.
    local tok
    tok="$(env -u GITHUB_TOKEN -u GH_TOKEN gh auth token 2>/dev/null || true)"
    if [[ -n "$tok" ]]; then
      printf '%s' "$tok"
      return 0
    fi
  fi
  return 1
}

if ! TOKEN="$(resolve_token)"; then
  cat >&2 <<'EOF'
error: no tap write credentials
Set repo secret HOMEBREW_TAP_TOKEN to a fine-grained PAT with Contents: Write
on BeqaKs/homebrew-tap only, or run on a self-hosted runner where
`env -u GITHUB_TOKEN -u GH_TOKEN gh auth token` works for Beqa.
EOF
  exit 1
fi

VERSION="$(
  python3 - "$FORMULA" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
m = re.search(r'(?m)^\s*version "([^"]+)"', text)
if not m:
    raise SystemExit("version not found in formula")
print(m.group(1))
PY
)"

WORK="$(mktemp -d)"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

echo "Cloning ${TAP_REPO}…"
git clone --depth 1 "https://x-access-token:${TOKEN}@github.com/${TAP_REPO}.git" "$WORK/tap"
cp "$FORMULA" "$WORK/tap/Formula/scope-guard.rb"
cp "$CASK" "$WORK/tap/Casks/scope-bar.rb"

cd "$WORK/tap"
git config user.name "$AUTHOR_NAME"
git config user.email "$AUTHOR_EMAIL"
export GIT_AUTHOR_NAME="$AUTHOR_NAME"
export GIT_AUTHOR_EMAIL="$AUTHOR_EMAIL"
export GIT_COMMITTER_NAME="$AUTHOR_NAME"
export GIT_COMMITTER_EMAIL="$AUTHOR_EMAIL"

if git diff --quiet -- Formula/scope-guard.rb Casks/scope-bar.rb; then
  echo "tap already at scope-guard/scope-bar ${VERSION}; nothing to commit"
  exit 0
fi

git add Formula/scope-guard.rb Casks/scope-bar.rb
git commit -m "scope-guard/scope-bar: ${VERSION}"
# Guard against a misconfigured runner identity leaking into history.
ae="$(git log -1 --format='%ae')"
ce="$(git log -1 --format='%ce')"
if [[ "$ae" != "$AUTHOR_EMAIL" || "$ce" != "$AUTHOR_EMAIL" ]]; then
  echo "error: tap commit email was ${ae}/${ce}, expected ${AUTHOR_EMAIL}" >&2
  exit 1
fi
git push origin HEAD:main
echo "Pushed ${TAP_REPO} → scope-guard/scope-bar ${VERSION}"
