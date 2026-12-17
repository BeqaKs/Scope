"""Claude Code PreToolUse hook — same policy engine as Cursor; Claude JSON I/O.

Docs (code.claude.com/docs/en/hooks): exit 2 blocks; exit 0 with no stdout means
no decision (normal permission flow). Explicit permissionDecision "allow" skips
Claude ask prompts — Scope never emits it (D031). Deny only; wrap mode uses
deny-until-scope-run with /bin/bash -c hints.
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


def _tool_path(tool_input: dict[str, Any]) -> str:
    for key in ("file_path", "filePath", "path", "notebook_path", "target_directory"):
        val = tool_input.get(key)
        if val:
            return str(val)
    return ""


def _glob_pattern_path(tool_input: dict[str, Any]) -> str:
    """Concrete prefix from Glob/Grep ``pattern`` so protect roots still match."""
    from scope.core.shell_paths import concrete_prefix_from_glob

    for key in ("pattern", "glob", "glob_pattern"):
        val = tool_input.get(key)
        if not val:
            continue
        prefix = concrete_prefix_from_glob(str(val))
        if prefix:
            return prefix
    return ""


def _normalize_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Map Claude PreToolUse stdin → shared policy payload fields."""
    tool_name = str(raw.get("tool_name") or raw.get("toolName") or "")
    tool_input = raw.get("tool_input") or raw.get("toolInput") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}

    command = ""
    file_path = ""
    action = ""
    url = ""
    if tool_name in {"Bash", "PowerShell", "Monitor"}:
        command = str(tool_input.get("command") or "")
    elif tool_name in {"Write", "Edit", "NotebookEdit", "MultiEdit"}:
        file_path = _tool_path(tool_input)
        action = "write"
    elif tool_name in {"Read", "Glob", "Grep", "LS"}:
        file_path = _tool_path(tool_input) or _glob_pattern_path(tool_input)
        action = "read"
    elif tool_name in {"WebFetch", "WebSearch"}:
        # Network tools — same default-deny as ActionKind.NETWORK (D079).
        action = "network"
        url = str(
            tool_input.get("url")
            or tool_input.get("URL")
            or tool_input.get("query")
            or ""
        )
    else:
        file_path = _tool_path(tool_input) or _glob_pattern_path(tool_input)
        command = str(tool_input.get("command") or "")

    cwd = raw.get("cwd") or raw.get("CWD")
    workspace_roots = raw.get("workspace_roots") or raw.get("workspaceRoots")
    out: dict[str, Any] = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "command": command,
        "file_path": file_path,
        "action": action,
        "cwd": cwd,
    }
    if url:
        out["url"] = url
    if workspace_roots is not None:
        out["workspace_roots"] = workspace_roots
    for key in ("CLAUDE_PROJECT_DIR", "project_dir", "projectDir"):
        if key in raw and raw[key]:
            out.setdefault("workspace_roots", [raw[key]])
            break
    env_proj = os.environ.get("CLAUDE_PROJECT_DIR")
    if env_proj and "workspace_roots" not in out:
        out["workspace_roots"] = [env_proj]
    return out


def _log_decision(
    payload: dict[str, Any],
    result: dict[str, Any],
    *,
    profile_name: str,
    workspace_source: str | None = None,
) -> None:
    try:
        from scope.activity.recorder import ActivityRecorder
        from scope.config.paths import scope_paths
        from scope.core.models import EvidenceKind

        paths = scope_paths()
        kwargs: dict[str, Any] = {
            "adapter": "claude_code",
            "profile": profile_name,
            "permission": result.get("permission"),
            "rule_id": result.get("rule_id"),
            "reason": result.get("reason")
            or result.get("user_message")
            or result.get("agent_message")
            or "",
            "command": str(payload.get("command") or "")[:500],
            "path": str(payload.get("file_path") or "")[:500],
            "tool_name": str(payload.get("tool_name") or ""),
            "wrap": result.get("rule_id") == "shell.require_scope_run",
            "wire": "deny" if result.get("permission") == "deny" else "passthrough",
        }
        if result.get("rule_name"):
            kwargs["rule_name"] = result.get("rule_name")
        if workspace_source:
            kwargs["workspace_source"] = workspace_source
        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "policy_decision",
            evidence=EvidenceKind.INFERRED,
            **kwargs,
        )
    except Exception:  # noqa: BLE001
        pass


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    from scope.adapters.policy_hook import evaluate_policy_payload

    payload = _normalize_payload(raw)
    result = evaluate_policy_payload(payload)
    profile_name = str(result.pop("_profile_name", None) or "unknown")
    ws_source = result.pop("_workspace_source", None)
    _log_decision(
        payload,
        result,
        profile_name=profile_name,
        workspace_source=str(ws_source) if ws_source else None,
    )
    return result


def main() -> int:
    from scope.adapters.hook_wire import claude_or_codex_wire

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

    stdout, code = claude_or_codex_wire(result)
    if stdout:
        try:
            sys.stdout.write(stdout)
        except OSError:
            return 2
    if code == 2:
        reason = (
            str(result.get("agent_message") or "")
            or str(result.get("user_message") or "")
            or str(result.get("reason") or "")
            or "Scope policy"
        )
        try:
            print(reason, file=sys.stderr)
        except OSError:
            pass
    return code


if __name__ == "__main__":
    raise SystemExit(main())
