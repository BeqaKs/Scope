"""Shared shell path-token helpers for policy and custom protect scans.

Best-effort only — not a shell AST. Strips everyday redirect / dd noise and
expands brace / glob forms agents emit against a concrete cwd.
"""

from __future__ import annotations

import glob as globmod
import os
import re
from pathlib import Path

# fd redirects (2>, 2>>, &>, &>>, >&), plain < > >>, and dd-style if=/of=.
_REDIRECT_PREFIX_RE = re.compile(r"^(?:(?:\d*)>&?|&>>?|>>?|<)+")
_ASSIGN_PATH_RE = re.compile(r"(?i)^(?:if|of|in|out|file|filename|key|identity(?:file)?|i)=")
_REDIRECT_TARGET_RE = re.compile(r"(?:(?:\d*)>&?|&>>?|>>?|<)\s*([^\s;|&]+)")
_DD_IO_RE = re.compile(r"(?i)(?:^|[\s;|&])(?:if|of)=([^\s;|&]+)")
_BRACE_RE = re.compile(r"\{([^{}]+)\}")
_GLOB_META_RE = re.compile(r"[*?\[]")

# Cap filesystem expansions so a hostile ``**/*`` cannot stall the hook.
_GLOB_EXPAND_LIMIT = 64


def strip_shell_path_noise(token: str) -> str:
    """Strip redirect / ``if=`` prefixes from an argv-like token."""
    raw = token.strip().strip("'\"")
    if not raw:
        return raw
    raw = _REDIRECT_PREFIX_RE.sub("", raw)
    raw = _ASSIGN_PATH_RE.sub("", raw)
    return raw.strip().strip("'\"")


def brace_expand_token(token: str) -> list[str]:
    """Expand one level of ``{a,b}`` forms; leave non-brace tokens alone."""
    match = _BRACE_RE.search(token)
    if match is None:
        return [token]
    body = match.group(1)
    if "," not in body:
        return [token]
    pre = token[: match.start()]
    post = token[match.end() :]
    out: list[str] = []
    for part in body.split(","):
        out.extend(brace_expand_token(f"{pre}{part}{post}"))
    return out


def token_has_shell_glob(token: str) -> bool:
    return bool(_GLOB_META_RE.search(token) or _BRACE_RE.search(token))


def expand_shell_glob_token(
    token: str,
    *,
    base: Path,
    limit: int = _GLOB_EXPAND_LIMIT,
) -> list[Path]:
    """Resolve brace/glob tokens against ``base``; return concrete paths.

    Non-glob tokens yield a single joined path (may not exist). Expansions are
    capped at ``limit`` matches.
    """
    cleaned = strip_shell_path_noise(token)
    if not cleaned or cleaned in {".", "./"}:
        return []
    hits: list[Path] = []
    seen: set[str] = set()

    def _add(path: Path) -> None:
        try:
            resolved = path.expanduser().resolve()
        except OSError:
            resolved = path
        key = str(resolved)
        if key in seen:
            return
        seen.add(key)
        hits.append(resolved)

    for variant in brace_expand_token(cleaned):
        if len(hits) >= limit:
            break
        if not _GLOB_META_RE.search(variant):
            raw = variant
            if raw.startswith("~/"):
                _add(Path.home() / raw[2:])
            elif raw == "~":
                _add(Path.home())
            elif os.path.isabs(raw):
                _add(Path(raw))
            else:
                _add(base / raw)
            continue
        # Relative globs are rooted at base; absolute globs stay absolute.
        if os.path.isabs(variant) or variant.startswith(("~/", "$")):
            pattern = str(Path(variant).expanduser())
        else:
            pattern = str(base / variant)
        recursive = "**" in variant
        try:
            matches = globmod.glob(pattern, recursive=recursive)
        except (OSError, ValueError, re.error):
            matches = []
        if not matches:
            # No filesystem hit yet — still score the non-meta prefix when it
            # names an existing protect root (e.g. NAMS/** before create).
            prefix = re.split(r"[*?{\[]", variant, maxsplit=1)[0].rstrip("/")
            if prefix:
                if os.path.isabs(prefix):
                    _add(Path(prefix))
                else:
                    _add(base / prefix)
            continue
        for match in matches:
            if len(hits) >= limit:
                break
            _add(Path(match))
    return hits


def collect_redirect_and_dd_targets(command: str) -> list[str]:
    """Path targets from ``<``/``>``/``2>``/``&>`` and ``dd if=/of=`` forms."""
    out: list[str] = []
    for match in _REDIRECT_TARGET_RE.finditer(command):
        tok = strip_shell_path_noise(match.group(1))
        if tok:
            out.append(tok)
    for match in _DD_IO_RE.finditer(command):
        tok = strip_shell_path_noise(match.group(1))
        if tok:
            out.append(tok)
    return out


def concrete_prefix_from_glob(pattern: str) -> str:
    """Longest non-glob prefix of a tool ``pattern`` / path glob (may be empty)."""
    cleaned = pattern.strip().strip("'\"")
    if not cleaned:
        return ""
    # Drop leading recursive glob noise: **/foo → foo, */bar → bar when useful.
    while cleaned.startswith("**/"):
        cleaned = cleaned[3:]
    while cleaned.startswith("*/"):
        cleaned = cleaned[2:]
    prefix = re.split(r"[*?{\[]", cleaned, maxsplit=1)[0]
    return prefix.rstrip("/")
