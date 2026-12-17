#!/usr/bin/env bash
# Compute the next automatic Homebrew prerelease from existing brew-v* tags.
#
# Scheme:
#   - Before any stable brew-vX.Y.Z tag: continue 1.0.0rcN (legacy).
#   - After latest stable S=A.B.C: emit (A.B.C+1)rcN, ignoring older
#     1.0.0rc* tags that sort below S (PEP 440 / Homebrew: rc < final).
#   Never prints a version <= the latest stable brew-v* tag.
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

# Bash 3.2 (macOS /bin/bash) has no mapfile — read into an array instead.
TAGS=()
while IFS= read -r _tag; do
  [[ -n "${_tag}" ]] || continue
  TAGS+=("${_tag}")
done < <(
  {
    git tag -l 'brew-v*' 2>/dev/null || true
    git ls-remote --tags origin 'brew-v*' 2>/dev/null \
      | awk '{print $2}' | sed 's#refs/tags/##' | sed 's#\^{}##' || true
  } | sort -u
)

VERSION="$(
  printf '%s\n' "${TAGS[@]:-}" | python3 -c '
import re
import sys

TAG_RE = re.compile(r"^brew-v(\d+)\.(\d+)\.(\d+)(?:rc(\d+))?$")


def parse(tag: str):
    m = TAG_RE.match(tag.strip())
    if not m:
        return None
    major, minor, patch = (int(m.group(i)) for i in (1, 2, 3))
    rc = m.group(4)
    # Finals outrank rc of the same X.Y.Z (PEP 440).
    if rc is None:
        return (major, minor, patch, 1, 0, f"{major}.{minor}.{patch}")
    return (
        major,
        minor,
        patch,
        0,
        int(rc),
        f"{major}.{minor}.{patch}rc{int(rc)}",
    )


parsed = []
for line in sys.stdin:
    p = parse(line)
    if p is not None:
        parsed.append(p)

if not parsed:
    print("1.0.0rc1")
    raise SystemExit(0)

stables = [p for p in parsed if p[3] == 1]
if not stables:
    rcs = [p[4] for p in parsed if p[0:3] == (1, 0, 0) and p[3] == 0]
    nxt = (max(rcs) if rcs else 0) + 1
    print(f"1.0.0rc{nxt}")
    raise SystemExit(0)

latest_stable = max(stables)
maj, minor, pat = latest_stable[0], latest_stable[1], latest_stable[2]
next_base = (maj, minor, pat + 1)
series_rcs = [p[4] for p in parsed if p[0:3] == next_base and p[3] == 0]
nxt = (max(series_rcs) if series_rcs else 0) + 1
version = f"{next_base[0]}.{next_base[1]}.{next_base[2]}rc{nxt}"

candidate = parse(f"brew-v{version}")
assert candidate is not None
if candidate <= latest_stable:
    print(
        f"error: refused version {version} <= latest stable {latest_stable[5]}",
        file=sys.stderr,
    )
    raise SystemExit(2)
print(version)
'
)"

TAG="brew-v${VERSION}"

if [[ "$MODE" == "tag" ]]; then
  printf '%s\n' "$TAG"
else
  printf '%s\n' "$VERSION"
fi
