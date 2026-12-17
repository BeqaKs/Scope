#!/usr/bin/env bash
# Point packaging/homebrew formula + cask at public GitHub Release browser URLs
# (no API asset id, no HOMEBREW_GITHUB_API_TOKEN). Accepts stable X.Y.Z or
# prerelease X.Y.ZrcN. The public BeqaKs/homebrew-tap is bumped only for stable
# cuts (see private-homebrew-release.yml); prerelease rewrites are for in-repo
# packaging mirrors / tests.
#
# Usage:
#   bash scripts/homebrew_set_public_assets.sh \
#     1.0.0 \
#     brew-v1.0.0 \
#     <sdist_sha256> \
#     <zip_sha256> \
#     [formula_path] [cask_path]
set -euo pipefail

VERSION="${1:?version}"
TAG="${2:?tag (e.g. brew-v1.0.0)}"
SDIST_SHA="${3:?sdist sha256}"
ZIP_SHA="${4:?zip sha256}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FORMULA="${5:-$ROOT/packaging/homebrew/Formula/scope-guard.rb}"
CASK="${6:-$ROOT/packaging/homebrew/Casks/scope-bar.rb}"
REPO="${SCOPE_GITHUB_REPO:-BeqaKs/Scope}"

[[ -f "$FORMULA" ]] || { echo "error: missing $FORMULA" >&2; exit 1; }
[[ -f "$CASK" ]] || { echo "error: missing $CASK" >&2; exit 1; }
[[ "$SDIST_SHA" =~ ^[0-9a-f]{64}$ ]] || { echo "error: bad sdist sha256" >&2; exit 1; }
[[ "$ZIP_SHA" =~ ^[0-9a-f]{64}$ ]] || { echo "error: bad zip sha256" >&2; exit 1; }
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(rc[0-9]+)?$ ]] || {
  echo "error: version must be X.Y.Z or X.Y.ZrcN (got ${VERSION})" >&2
  exit 1
}

python3 - "$FORMULA" "$CASK" "$REPO" "$VERSION" "$TAG" "$SDIST_SHA" "$ZIP_SHA" <<'PY'
from pathlib import Path
import re
import sys

(
    formula_path,
    cask_path,
    repo,
    version,
    tag,
    sdist_sha,
    zip_sha,
) = sys.argv[1:8]

sdist_url = (
    f"https://github.com/{repo}/releases/download/{tag}/"
    f"getscope-{version}.tar.gz"
)
zip_url = (
    f"https://github.com/{repo}/releases/download/{tag}/"
    f"ScopeBar-{version}.zip"
)


def set_version_sha(text: str, version: str, sha: str) -> str:
    text, n = re.subn(
        r'(?m)^(\s*)version "[^"]+"',
        rf'\1version "{version}"',
        text,
        count=1,
    )
    if n != 1:
        raise SystemExit("could not patch version")
    text, n = re.subn(
        r'(?m)^(\s*)sha256 "[0-9a-f]{64}"',
        rf'\1sha256 "{sha}"',
        text,
        count=1,
    )
    if n != 1:
        raise SystemExit("could not patch sha256")
    return text


def strip_private_auth(text: str) -> str:
    # Drop optional private-asset token preamble (formula or cask).
    text = re.sub(
        r"(?m)^\s*github_api_token = ENV\.fetch\([^\n]+\n"
        r"\s*download_headers = \[[^\n]+\n"
        r"\s*download_headers << [^\n]+\n",
        "",
        text,
        count=1,
    )
    return text


def set_public_url(text: str, url: str, *, header_key: str) -> str:
    # Multi-line private API url + headers/header: → single public url.
    text2, n = re.subn(
        rf'url "https://api\.github\.com/repos/[^"]+/releases/assets/\d+",\s*\n'
        rf'\s*{header_key}: download_headers\n',
        f'url "{url}"\n',
        text,
        count=1,
    )
    if n == 1:
        return text2
    # Already a single-line GitHub URL (tag tarball or browser download).
    text2, n = re.subn(
        r'url "https://github\.com/[^"]+"',
        f'url "{url}"',
        text,
        count=1,
    )
    if n == 1:
        return text2
    raise SystemExit(f"could not patch url (expected API asset or github.com url)")


formula = Path(formula_path)
ft = formula.read_text(encoding="utf-8")
ft = strip_private_auth(ft)
ft = set_public_url(ft, sdist_url, header_key="headers")
ft = set_version_sha(ft, version, sdist_sha)
# Refresh brew-v* / asset name mentions in comments.
ft = re.sub(r"brew-v[0-9][\w.]*", f"brew-v{version}", ft)
ft = re.sub(
    r"(?:getscope|scope_guard)-[0-9][\w.]*\.tar\.gz",
    f"getscope-{version}.tar.gz",
    ft,
)
ft = re.sub(r"ScopeBar-[0-9][\w.]*\.zip", f"ScopeBar-{version}.zip", ft)
# Soften private-asset comments when switching to public.
ft = re.sub(
    r"(?m)^(\s*)# Private release sdist via GitHub API asset URL.*\n"
    r"(\s*#.*\n){0,3}",
    (
        "  # Public Release sdist (browser download URL; no token).\n"
        f"  # Asset: getscope-{version}.tar.gz on tag {tag}.\n"
    ),
    ft,
    count=1,
)
formula.write_text(ft, encoding="utf-8")

cask = Path(cask_path)
ct = cask.read_text(encoding="utf-8")
ct = strip_private_auth(ct)
ct = set_public_url(ct, zip_url, header_key="header")
ct = set_version_sha(ct, version, zip_sha)
ct = re.sub(r"brew-v[0-9][\w.]*", f"brew-v{version}", ct)
ct = re.sub(r"ScopeBar-[0-9][\w.]*\.zip", f"ScopeBar-{version}.zip", ct)
ct = re.sub(
    r"(?m)^(\s*)# Private release zip via GitHub API asset URL.*\n"
    r"(\s*#.*\n){0,4}",
    (
        "  # Public Release zip (browser download URL; no token).\n"
        f"  # Asset: ScopeBar-{version}.zip on tag {tag}.\n"
    ),
    ct,
    count=1,
)
cask.write_text(ct, encoding="utf-8")

print(f"updated {formula_path}")
print(f"  version={version} url={sdist_url} sha256={sdist_sha}")
print(f"updated {cask_path}")
print(f"  version={version} url={zip_url} sha256={zip_sha}")
PY
