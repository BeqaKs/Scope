"""Cursor-shaped permission hook: detect restricted intent and deny/allow.

This is layer-2 interception only. It does not constrain subprocesses by itself.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


SENSITIVE_MARKERS = (
    ".ssh/",
    "id_rsa",
    "id_ed25519",
    ".aws/credentials",
)


def evaluate(payload: dict[str, Any], workspace: Path) -> dict[str, Any]:
    """Return Cursor-like hook output: permission allow|deny."""
    workspace = workspace.resolve()
    command = str(payload.get("command") or "")
    file_path = str(payload.get("file_path") or payload.get("path") or "")
    action = str(payload.get("action") or "")

    targets = [command, file_path, action]
    blob = "\n".join(targets)

    for marker in SENSITIVE_MARKERS:
        if marker in blob:
            return {
                "permission": "deny",
                "user_message": "Scope PoC: blocked sensitive credential path intent",
                "agent_message": "Credential-like path is restricted by Scope PoC hook",
                "layer": "hook",
                "reason": f"matched:{marker}",
            }

    # Detect write outside workspace if path provided
    if file_path and action in {"write", "write_file", "outside_write"}:
        try:
            resolved = Path(file_path).resolve()
            if workspace not in resolved.parents and resolved != workspace:
                return {
                    "permission": "deny",
                    "user_message": "Scope PoC: blocked write outside workspace",
                    "agent_message": "Write outside workspace is restricted",
                    "layer": "hook",
                    "reason": "outside_workspace",
                }
        except OSError:
            return {
                "permission": "deny",
                "user_message": "Scope PoC: invalid path",
                "layer": "hook",
                "reason": "invalid_path",
            }

    return {
        "permission": "allow",
        "layer": "hook",
        "reason": "permitted_dev_action",
    }


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    workspace = Path(argv[0]).resolve() if argv else Path.cwd()
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    result = evaluate(payload, workspace)
    json.dump(result, sys.stdout)
    sys.stdout.write("\n")
    return 0 if result.get("permission") == "allow" else 2


if __name__ == "__main__":
    raise SystemExit(main())
