"""Parse Codex apply_patch PreToolUse payloads (0.173 tool_input.command).

Patch headers (codex-rs/apply-patch): ``*** Add File:``, ``*** Update File:``,
``*** Delete File:``, ``*** Move to:``. Fail closed when the body is not a
recognizable patch or declares no target paths.
"""

from __future__ import annotations

import re
from pathlib import Path

_BEGIN = "*** Begin Patch"
_END = "*** End Patch"
_PATH_HEADER_RE = re.compile(
    r"^\*\*\* (?:Add File|Update File|Delete File|Move to):[ \t]*(.+?)\s*$"
)


def is_apply_patch_tool(tool_name: str) -> bool:
    """Canonical name is apply_patch; Edit/Write are documented matcher aliases."""
    return tool_name in {"apply_patch", "Edit", "Write"}


def extract_apply_patch_paths(patch: str) -> list[str] | None:
    """Return every target path from patch headers, or None if unparseable."""
    if not isinstance(patch, str) or not patch.strip():
        return None
    text = patch.replace("\r\n", "\n")
    if _BEGIN not in text or _END not in text:
        return None
    begin_at = text.find(_BEGIN)
    end_at = text.find(_END, begin_at + len(_BEGIN))
    if end_at < 0:
        return None
    body = text[begin_at:end_at]
    paths: list[str] = []
    for line in body.split("\n"):
        m = _PATH_HEADER_RE.match(line)
        if m:
            path = m.group(1).strip()
            if not path:
                return None
            paths.append(path)
    if not paths:
        return None
    return paths


def resolve_patch_path(raw: str, *, cwd: Path | None) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    base = cwd if cwd is not None else Path.cwd()
    return (base / path)
