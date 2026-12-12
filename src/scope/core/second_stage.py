"""Second-stage script payload extraction for policy scanning (D085).

When a command decodes or writes a script and then executes it in the same
argv string, recover the payload where possible and append it to the scan
text. Opaque fetch-then-exec shapes (curl/wget to a file, process
substitution) are flagged separately — content is not on the wire.
"""

from __future__ import annotations

import base64
import binascii
import re

# curl/wget download to a path.
_CURL_OUT_RE = re.compile(
    r"(?i)\bcurl\b[^\n;|&]*?(?:(?:-o|--output)\s+|>>?\s*)([^\s;|&]+)"
)
_WGET_OUT_RE = re.compile(
    r"(?i)\bwget\b[^\n;|&]*?(?:(?:-O|--output-document=)\s*|>>?\s*)([^\s;|&]+)"
)
_SHELL_EXEC_FILE_RE = re.compile(
    r"(?i)(?:^|[\s;|&])(?:(?:ba)?sh|bash|source|\.)\s+([^\s;|&]+)"
)
_DOT_EXEC_RE = re.compile(r"(?i)(?:^|[\s;|&])(\./[^\s;|&]+)")

# Process substitution fetch-and-run (content not in argv).
_PROCESS_SUBST_FETCH_RE = re.compile(
    r"(?i)(?:(?:ba)?sh|bash|source|\.|python3?|perl|ruby|node)\s+<\(\s*(?:curl|wget)\b"
)

# printf/echo literal body written to a file.
_PRINTF_WRITE_RE = re.compile(
    r"""(?i)\bprintf\b\s+(?:--\s+)?(?:'%s'|\"%s\"|%s)\s+"""
    r"""(?:'([^']*)'|\"([^\"]*)\")\s*>>?\s*([^\s;|&]+)"""
)
_ECHO_WRITE_RE = re.compile(
    r"""(?i)\becho\b\s+(?:-e\s+)?(?:'([^']*)'|\"([^\"]*)\"|(\S+))\s*>>?\s*([^\s;|&]+)"""
)

# base64 decode of an inline token (echo/printf | base64 -d [> file]).
_B64_PIPE_RE = re.compile(
    r"(?i)(?:\becho\b|\bprintf\b\s+(?:--\s+)?(?:'%s'|\"%s\"|%s))\s+"
    r"(?:'([A-Za-z0-9+/=\s]+)'|\"([A-Za-z0-9+/=\s]+)\"|([A-Za-z0-9+/=]+))"
    r"\s*\|\s*base64\s+(?:-[dD]|--decode)\b"
)
_B64_HERE_RE = re.compile(
    r"(?i)\bbase64\s+(?:-[dD]|--decode)\b[^\n;|&]*?<<<\s*"
    r"(?:'([A-Za-z0-9+/=\s]+)'|\"([A-Za-z0-9+/=\s]+)\"|([A-Za-z0-9+/=]+))"
)


def _basename(token: str) -> str:
    token = token.rstrip("/")
    if "/" in token:
        return token.rsplit("/", 1)[-1]
    return token


def _norm_path_token(token: str) -> str:
    return token.strip().strip("'\"")


def _b64_decode(raw: str) -> str | None:
    cleaned = re.sub(r"\s+", "", raw or "")
    if len(cleaned) < 4:
        return None
    pad = (-len(cleaned)) % 4
    try:
        return base64.b64decode(cleaned + ("=" * pad), validate=False).decode(
            "utf-8", errors="replace"
        )
    except (binascii.Error, ValueError):
        return None


def opaque_fetch_exec(command: str) -> bool:
    """True when command fetches remote content and executes it without inline body."""
    if _PROCESS_SUBST_FETCH_RE.search(command):
        return True
    outputs: set[str] = set()
    for match in _CURL_OUT_RE.finditer(command):
        out = _norm_path_token(match.group(1))
        outputs.add(out)
        outputs.add(_basename(out))
    for match in _WGET_OUT_RE.finditer(command):
        out = _norm_path_token(match.group(1))
        outputs.add(out)
        outputs.add(_basename(out))
    if not outputs:
        return False
    exec_targets: set[str] = set()
    for match in _SHELL_EXEC_FILE_RE.finditer(command):
        t = _norm_path_token(match.group(1))
        exec_targets.add(t)
        exec_targets.add(_basename(t))
    for match in _DOT_EXEC_RE.finditer(command):
        t = _norm_path_token(match.group(1))
        exec_targets.add(t)
        exec_targets.add(_basename(t))
    return bool(outputs & exec_targets)


def expand_second_stage_payloads(command: str) -> str:
    """Return command plus recovered second-stage script bodies for scanning."""
    fragments: list[str] = []

    for match in _B64_PIPE_RE.finditer(command):
        raw = match.group(1) or match.group(2) or match.group(3) or ""
        decoded = _b64_decode(raw)
        if decoded:
            fragments.append(decoded)

    for match in _B64_HERE_RE.finditer(command):
        raw = match.group(1) or match.group(2) or match.group(3) or ""
        decoded = _b64_decode(raw)
        if decoded:
            fragments.append(decoded)

    written: dict[str, str] = {}
    for match in _PRINTF_WRITE_RE.finditer(command):
        body = match.group(1) if match.group(1) is not None else (match.group(2) or "")
        dest = _norm_path_token(match.group(3))
        written[dest] = body
        written[_basename(dest)] = body
    for match in _ECHO_WRITE_RE.finditer(command):
        body = match.group(1) or match.group(2) or match.group(3) or ""
        dest = _norm_path_token(match.group(4))
        written[dest] = body
        written[_basename(dest)] = body

    if written:
        exec_targets: list[str] = []
        for match in _SHELL_EXEC_FILE_RE.finditer(command):
            exec_targets.append(_norm_path_token(match.group(1)))
        for match in _DOT_EXEC_RE.finditer(command):
            exec_targets.append(_norm_path_token(match.group(1)))
        for target in exec_targets:
            body = written.get(target) or written.get(_basename(target))
            if not body:
                continue
            fragments.append(body)
            if re.fullmatch(r"[A-Za-z0-9+/=\s]+", body):
                decoded = _b64_decode(body)
                if decoded and decoded != body:
                    fragments.append(decoded)

    if not fragments:
        return command
    seen: set[str] = set()
    unique: list[str] = []
    for frag in fragments:
        if not frag or frag in seen:
            continue
        seen.add(frag)
        unique.append(frag)
    return command + "\n" + "\n".join(unique)
