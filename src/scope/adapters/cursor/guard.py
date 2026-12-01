"""Cursor-shaped permission hook installed by Scope (Phase 1).

Layer: hook only — advisory/configured relative to OS enforcement.
Reads SCOPE_PROFILE_MARKERS (JSON list) from the environment when set;
otherwise uses a built-in credential marker list.
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

DEFAULT_MARKERS = [
    ".ssh/",
    "id_rsa",
    "id_ed25519",
    ".aws/credentials",
    ".gnupg/",
    ".kube/config",
]

DESTRUCTIVE_RE = re.compile(
    r"(?i)(^|\s|;|&&|\|\|)(rm\s+-rf\s+/|mkfs\.|dd\s+if=.*of=/dev/|shutdown\b|reboot\b)"
)


def _markers() -> list[str]:
    raw = os.environ.get("SCOPE_PROFILE_MARKERS")
    if not raw:
        return list(DEFAULT_MARKERS)
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [str(x) for x in data]
    except json.JSONDecodeError:
        pass
    return list(DEFAULT_MARKERS)


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    command = str(payload.get("command") or "")
    file_path = str(payload.get("file_path") or payload.get("path") or "")
    blob = f"{command}\n{file_path}"
    for marker in _markers():
        if marker and marker in blob:
            return {
                "permission": "deny",
                "user_message": f"Scope: blocked sensitive path intent ({marker})",
                "agent_message": "Credential-like or sensitive path is restricted by the Scope profile hook.",
            }
    block_destructive = os.environ.get("SCOPE_BLOCK_DESTRUCTIVE", "1") not in {"0", "false", "False"}
    if block_destructive and command and DESTRUCTIVE_RE.search(command):
        return {
            "permission": "deny",
            "user_message": "Scope: blocked destructive shell pattern",
            "agent_message": "Destructive command pattern is restricted by the Scope profile hook.",
        }
    prefer_ask = os.environ.get("SCOPE_PREFER_ASK", "0") in {"1", "true", "True"}
    if prefer_ask and command.strip():
        # Strict profile: unknown shell asks rather than auto-allowing.
        # beforeReadFile may not honor ask the same way; only use for shell-ish payloads.
        if "command" in payload and file_path == "":
            return {
                "permission": "ask",
                "user_message": "Scope Strict: approve this shell command?",
            }
    return {"permission": "allow"}


def main() -> int:
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    result = evaluate(payload)
    json.dump(result, sys.stdout)
    sys.stdout.write("\n")
    if result.get("permission") == "deny":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
