"""Codex PreToolUse hook — same policy engine; deny-only wire (D031).

Requires the user to trust the hook via Codex `/hooks` before it runs.
Policy allow → empty stdout / exit 0 so Codex's own approval_policy still applies.
Never emit permissionDecision allow (would loosen provider limits).

apply_patch (0.173): tool_input.command is the patch body; paths come from
Add/Update/Delete/Move headers — fail closed when unparseable.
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
    from scope.adapters.codex.apply_patch import is_apply_patch_tool

    tool_name = str(raw.get("tool_name") or raw.get("toolName") or "")
    tool_input = raw.get("tool_input") or raw.get("toolInput") or raw.get("arguments") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    command = str(tool_input.get("command") or raw.get("command") or "")
    file_paths: list[str] = []
    for key in ("file_path", "path", "notebook_path"):
        val = tool_input.get(key) or (raw.get(key) if key == "file_path" else None)
        if val:
            file_paths.append(str(val))
            break
    edits = tool_input.get("edits")
    if isinstance(edits, list):
        for edit in edits:
            if not isinstance(edit, dict):
                continue
            for key in ("file_path", "filePath", "path"):
                val = edit.get(key)
                if val:
                    file_paths.append(str(val))
                    break
    if not file_paths:
        from scope.core.shell_paths import concrete_prefix_from_glob

        for key in ("pattern", "glob", "glob_pattern"):
            val = tool_input.get(key)
            if val:
                file_paths.append(concrete_prefix_from_glob(str(val)) or str(val))
                break
    seen: set[str] = set()
    unique_paths: list[str] = []
    for item in file_paths:
        if item not in seen:
            seen.add(item)
            unique_paths.append(item)
    file_path = unique_paths[0] if unique_paths else ""
    read_tools = {"Read", "Glob", "Grep", "LS", "read", "glob", "grep", "ls"}
    write_tools = {"Write", "Edit", "NotebookEdit", "MultiEdit", "write", "edit"}
    action = ""
    if file_path and not command:
        if tool_name in write_tools:
            action = "write"
        elif tool_name in read_tools or tool_name:
            action = "read"
    cwd = raw.get("cwd") or raw.get("CWD")
    roots = raw.get("workspace_roots") or raw.get("workspaceRoots")
    out: dict[str, Any] = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name or "Bash",
        "command": "" if is_apply_patch_tool(tool_name) else command,
        "file_path": file_path,
        "action": action if not is_apply_patch_tool(tool_name) else "write",
        "cwd": cwd,
        "patch_command": command if is_apply_patch_tool(tool_name) else "",
        "_file_paths": unique_paths,
    }
    if roots is not None:
        out["workspace_roots"] = roots
    env_ws = os.environ.get("CODEX_PROJECT_DIR") or os.environ.get("CLAUDE_PROJECT_DIR")
    if env_ws and "workspace_roots" not in out:
        out["workspace_roots"] = [env_ws]
    return out


def _log_decision(payload: dict[str, Any], result: dict[str, Any], *, profile_name: str) -> None:
    try:
        from scope.activity.recorder import ActivityRecorder
        from scope.config.paths import scope_paths
        from scope.core.models import EvidenceKind

        paths = scope_paths()
        fields = {
            "adapter": "codex",
            "profile": profile_name,
            "permission": result.get("permission"),
            "rule_id": result.get("rule_id"),
            "reason": result.get("reason")
            or result.get("user_message")
            or result.get("agent_message")
            or "",
            "command": str(payload.get("command") or payload.get("patch_command") or "")[:500],
            "path": str(payload.get("file_path") or "")[:500],
            "wire": "deny" if result.get("permission") == "deny" else "passthrough",
        }
        if result.get("rule_name"):
            fields["rule_name"] = result.get("rule_name")
        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "policy_decision",
            evidence=EvidenceKind.INFERRED,
            **fields,
        )
    except Exception:  # noqa: BLE001
        pass


def _evaluate_apply_patch(payload: dict[str, Any]) -> dict[str, Any]:
    from scope.adapters.codex.apply_patch import extract_apply_patch_paths, resolve_patch_path
    from scope.adapters.policy_hook import evaluate_policy_payload

    patch = str(payload.get("patch_command") or "")
    paths = extract_apply_patch_paths(patch)
    if paths is None:
        return {
            "permission": "deny",
            "user_message": "Scope: unparseable apply_patch payload",
            "agent_message": "Scope fail-closed: could not parse apply_patch targets.",
            "rule_id": "hook.apply_patch_unparseable",
            "reason": "unparseable apply_patch",
            "_profile_name": "unknown",
        }

    cwd_raw = payload.get("cwd")
    cwd = Path(str(cwd_raw)) if cwd_raw else None
    last_allow: dict[str, Any] | None = None
    for raw_path in paths:
        target = resolve_patch_path(raw_path, cwd=cwd)
        file_payload = {
            "hook_event_name": "PreToolUse",
            "tool_name": "apply_patch",
            "file_path": str(target),
            "action": "write",
            "cwd": payload.get("cwd"),
        }
        if "workspace_roots" in payload:
            file_payload["workspace_roots"] = payload["workspace_roots"]
        result = evaluate_policy_payload(file_payload)
        if result.get("permission") == "deny":
            result["file_path"] = str(target)
            return result
        last_allow = result
    return last_allow or {
        "permission": "allow",
        "rule_id": "hook.apply_patch_empty",
        "reason": "no paths",
        "_profile_name": "unknown",
    }


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    from scope.adapters.codex.apply_patch import is_apply_patch_tool
    from scope.adapters.policy_hook import evaluate_policy_payload

    payload = _normalize_payload(raw)
    file_paths = payload.pop("_file_paths", None) or []
    if not isinstance(file_paths, list):
        file_paths = []
    tool_name = str(payload.get("tool_name") or "")
    if is_apply_patch_tool(tool_name):
        patch = str(payload.get("patch_command") or "")
        # Write/Edit may carry file_path without a patch body (matcher aliases).
        if payload.get("file_path") and not patch.strip():
            result = evaluate_policy_payload(payload)
        else:
            result = _evaluate_apply_patch(payload)
    else:
        trials = file_paths or ([str(payload["file_path"])] if payload.get("file_path") else [""])
        result = None
        for path in trials:
            trial = dict(payload)
            trial["file_path"] = path
            result = evaluate_policy_payload(trial)
            if result.get("permission") == "deny":
                break
        assert result is not None
    profile_name = str(result.pop("_profile_name", None) or "unknown")
    result.pop("_workspace_source", None)
    _log_decision(payload, result, profile_name=profile_name)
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
