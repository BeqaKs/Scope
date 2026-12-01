"""Codex PreToolUse hook — same policy engine; Codex JSON decision shape.

Requires the user to trust the hook via Codex `/hooks` before it runs.
Until a live trusted session is verified, label remains configured-unverified.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve()
for candidate in (_HERE.parents[3], _HERE.parents[2], *_HERE.parents[:4]):
    if (candidate / "scope").is_dir() or (candidate / "scope" / "__init__.py").is_file():
        sys.path.insert(0, str(candidate))
        break

_MAX_STDIN_BYTES = 1_000_000


def _normalize_payload(raw: dict[str, Any]) -> dict[str, Any]:
    tool_name = str(raw.get("tool_name") or raw.get("toolName") or "")
    tool_input = raw.get("tool_input") or raw.get("toolInput") or raw.get("arguments") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    command = str(tool_input.get("command") or raw.get("command") or "")
    file_path = str(
        tool_input.get("file_path")
        or tool_input.get("path")
        or raw.get("file_path")
        or ""
    )
    cwd = raw.get("cwd") or raw.get("CWD")
    roots = raw.get("workspace_roots") or raw.get("workspaceRoots")
    out: dict[str, Any] = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name or "Bash",
        "command": command,
        "file_path": file_path,
        "action": "write" if file_path and not command else "",
        "cwd": cwd,
    }
    if roots is not None:
        out["workspace_roots"] = roots
    env_ws = os.environ.get("CODEX_PROJECT_DIR") or os.environ.get("CLAUDE_PROJECT_DIR")
    if env_ws and "workspace_roots" not in out:
        out["workspace_roots"] = [env_ws]
    return out


def _codex_response(permission: str, reason: str) -> dict[str, Any]:
    decision = "deny" if permission == "deny" else "allow"
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def _log_decision(payload: dict[str, Any], result: dict[str, Any], *, profile_name: str) -> None:
    try:
        from scope.activity.recorder import ActivityRecorder
        from scope.config.paths import scope_paths
        from scope.core.models import EvidenceKind

        paths = scope_paths()
        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "policy_decision",
            evidence=EvidenceKind.INFERRED,
            adapter="codex",
            profile=profile_name,
            permission=result.get("permission"),
            rule_id=result.get("rule_id"),
            reason=result.get("reason")
            or result.get("user_message")
            or result.get("agent_message")
            or "",
            command=str(payload.get("command") or "")[:500],
            path=str(payload.get("file_path") or "")[:500],
        )
    except Exception:  # noqa: BLE001
        pass


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    from scope.adapters.policy_hook import evaluate_policy_payload

    payload = _normalize_payload(raw)
    result = evaluate_policy_payload(payload)
    profile_name = str(result.pop("_profile_name", None) or "unknown")
    result.pop("_workspace_source", None)
    _log_decision(payload, result, profile_name=profile_name)
    return result


def main() -> int:
    payload: dict[str, Any] = {}
    try:
        raw_text = sys.stdin.read(_MAX_STDIN_BYTES + 1)
        if len(raw_text) > _MAX_STDIN_BYTES:
            raise ValueError("stdin exceeds size limit")
        if not raw_text.strip():
            raise ValueError("empty stdin")
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError("hook payload must be a JSON object")
        payload = parsed
        result = evaluate(payload)
    except Exception as exc:  # noqa: BLE001
        result = {
            "permission": "deny",
            "user_message": f"Scope: hook failed closed ({type(exc).__name__})",
            "agent_message": "Scope policy hook error; denying for safety.",
            "rule_id": "hook.fail_closed",
            "reason": f"hook failed closed ({type(exc).__name__})",
        }
        try:
            print(traceback.format_exc(), file=sys.stderr)
        except OSError:
            pass
        try:
            _log_decision(payload, result, profile_name="unknown")
        except Exception:  # noqa: BLE001
            pass

    reason = (
        str(result.get("agent_message") or "")
        or str(result.get("user_message") or "")
        or str(result.get("reason") or "")
        or "Scope policy"
    )
    out = _codex_response(str(result.get("permission") or "deny"), reason)
    try:
        json.dump(out, sys.stdout)
        sys.stdout.write("\n")
    except OSError:
        return 2
    if result.get("permission") == "deny":
        try:
            print(reason, file=sys.stderr)
        except OSError:
            pass
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
