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
# Shell ``VAR=value`` assignments (path often lives only on the RHS).
_SHELL_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
# GNU-style ``--output=PATH`` / ``--file=PATH``.
_LONG_OPT_EQ_RE = re.compile(r"^--[A-Za-z0-9][A-Za-z0-9_-]*=(.*)$")
# Single-letter glued flags: ``-oPATH``, ``-fPATH``, ``-rPATH`` (not ``-la``).
_GLUED_SHORT_OPT_RE = re.compile(r"^-([A-Za-z])(.+)$")
_BARE_NAME_RE = re.compile(r"^[A-Za-z_][\w.-]*$")
# Comma braces only — never ``${HOME}`` / ``${VAR}`` parameter expansion.
_BRACE_EXPAND_RE = re.compile(r"(?<!\$)\{([^{}]+,[^{}]*)\}")
_GLOB_META_RE = re.compile(r"[*?\[]")
_PARAM_BRACE_RE = re.compile(r"\$\{[^{}]+\}")
_ARGV_TOKEN_RE = re.compile(r"[^\s;|&\"']+")

# Cap filesystem expansions so a hostile ``**/*`` cannot stall the hook.
_GLOB_EXPAND_LIMIT = 64


def _glued_flag_rest_usable(rest: str) -> bool:
    """True when a single-letter flag's glued remainder looks like a path/name."""
    if not rest or rest.startswith("-"):
        return False
    if "/" in rest or rest.startswith(("~", ".", "$")):
        return True
    if rest.lower().startswith("file:"):
        return True
    # ``ruby -rNAMS``, ``grep -fsecrets`` — not ``head -n2`` / ``gcc -O2``.
    return bool(_BARE_NAME_RE.fullmatch(rest) and not rest.isdigit())


def strip_shell_path_noise(token: str) -> str:
    """Strip redirect / assignment / glued-flag / ``file://`` noise from a token."""
    raw = token.strip().strip("'\"")
    if not raw:
        return raw

    assign = _SHELL_ASSIGN_RE.match(raw)
    if assign and assign.group(2):
        raw = assign.group(2).strip().strip("'\"")

    long_opt = _LONG_OPT_EQ_RE.match(raw)
    if long_opt:
        raw = long_opt.group(1).strip().strip("'\"")

    glued = _GLUED_SHORT_OPT_RE.match(raw)
    if glued and _glued_flag_rest_usable(glued.group(2)):
        raw = glued.group(2).strip().strip("'\"")

    lower = raw.lower()
    if lower.startswith("file://"):
        raw = raw[7:]
    elif lower.startswith("file:"):
        raw = raw[5:]

    # Git pathspecs (``:NAMS/ledger.txt``) — not ``:(literal)…`` magic.
    if raw.startswith(":") and not raw.startswith(":("):
        maybe = raw[1:]
        if _glued_flag_rest_usable(maybe) or maybe.startswith(("/", "~", ".", "$")):
            raw = maybe

    raw = _REDIRECT_PREFIX_RE.sub("", raw)
    raw = _ASSIGN_PATH_RE.sub("", raw)
    return raw.strip().strip("'\"")


def dequote_command_for_path_scan(command: str) -> str:
    """Join quote-broken path spellings (``NA\"MS/x`` → ``NAMS/x``) for scanning."""
    return command.replace("'", "").replace('"', "")


def iter_shell_argv_tokens(command: str) -> list[str]:
    """Argv-like tokens from ``command``, plus a dequoted pass when quotes differ."""
    seen: set[str] = set()
    out: list[str] = []
    for view in (command, dequote_command_for_path_scan(command)):
        for tok in _ARGV_TOKEN_RE.findall(view):
            if tok not in seen:
                seen.add(tok)
                out.append(tok)
    return out


def _expand_home_refs(raw: str, *, base: Path | None = None) -> str:
    home = str(Path.home())
    if raw == "~":
        return home
    if raw.startswith("~/"):
        return str(Path.home() / raw[2:])
    expanded = raw.replace("${HOME}", home).replace("$HOME", home)
    if base is not None:
        root = str(base)
        expanded = expanded.replace("${PWD}", root).replace("$PWD", root)
    return expanded


def brace_expand_token(token: str) -> list[str]:
    """Expand ``{a,b}`` forms; leave ``${VAR}`` and non-brace tokens alone."""
    match = _BRACE_EXPAND_RE.search(token)
    if match is None:
        return [token]
    body = match.group(1)
    pre = token[: match.start()]
    post = token[match.end() :]
    out: list[str] = []
    for part in body.split(","):
        out.extend(brace_expand_token(f"{pre}{part}{post}"))
    return out


def token_has_shell_glob(token: str) -> bool:
    if _GLOB_META_RE.search(token):
        return True
    return _BRACE_EXPAND_RE.search(token) is not None


def expand_shell_glob_token(
    token: str,
    *,
    base: Path,
    limit: int = _GLOB_EXPAND_LIMIT,
) -> list[Path]:
    """Resolve brace/glob tokens against ``base``; return concrete paths.

    Non-glob tokens yield a single joined path (may not exist). Expansions are
    capped at ``limit`` matches. ``$HOME`` / ``${HOME}`` / ``~`` are expanded.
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
        expanded = _expand_home_refs(variant, base=base)
        if not _GLOB_META_RE.search(expanded):
            if os.path.isabs(expanded):
                _add(Path(expanded))
            else:
                _add(base / expanded)
            continue
        # Relative globs are rooted at base; absolute globs stay absolute.
        if os.path.isabs(expanded):
            pattern = expanded
        else:
            pattern = str(base / expanded)
        recursive = "**" in expanded
        try:
            matches = globmod.glob(pattern, recursive=recursive)
        except (OSError, ValueError, re.error):
            matches = []
        if not matches:
            # No filesystem hit yet — still score the non-meta prefix when it
            # names an existing protect root (e.g. NAMS/** before create).
            prefix = concrete_prefix_from_glob(expanded)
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
    # Keep ${VAR} intact so ``{`` inside parameter expansion is not glob meta.
    placeholders: list[str] = []

    def _keep(match: re.Match[str]) -> str:
        placeholders.append(match.group(0))
        return f"\x00{len(placeholders) - 1}\x00"

    masked = _PARAM_BRACE_RE.sub(_keep, cleaned)
    # Split on glob meta and on comma-brace starts, not on ${.
    prefix = re.split(r"[*?\[\]]|(?<!\$)\{", masked, maxsplit=1)[0]
    for index, value in enumerate(placeholders):
        prefix = prefix.replace(f"\x00{index}\x00", value)
    return prefix.rstrip("/")
