"""Map PreToolUse payloads from file-hook agents onto the shared policy payload.

Covers Devin Local, Cline (CLI ``tool_call`` and extension ``preToolUse``
shapes), Gemini CLI, Antigravity CLI (``toolCall`` / ``CommandLine`` / ``Path``),
GitHub Copilot and Kiro. A tool call may expand to several
policy payloads (one per command or path); unparseable calls to tools that can
write or run code are rejected fail-closed.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scope.adapters.codex.apply_patch import extract_apply_patch_paths, resolve_patch_path

PROJECT_DIR_ENV_VARS = ("DEVIN_PROJECT_DIR", "GEMINI_PROJECT_DIR", "CLAUDE_PROJECT_DIR")

_SHELL_TOOLS = frozenset(
    {
        "bash",
        "powershell",
        "exec",
        "run_shell_command",
        "run_commands",
        "execute_bash",
        "execute_command",
        "execute_shell",
        "shell",
        "run_command",
        "run_terminal_cmd",
        "terminal",
    }
)
_READ_TOOLS = frozenset(
    {
        "read",
        "read_file",
        "read_files",
        "view",
        "read_many_files",
        "read_multiple_files",
        "fs_read",
        "notebook_read",
        "list_directory",
        "glob",
        "grep",
        "search_files",
        "find_by_name",
        "list_dir",
        "ls",
    }
)
_WRITE_TOOLS = frozenset(
    {
        "write",
        "edit",
        "create",
        "write_file",
        "replace",
        "editor",
        "str_replace_editor",
        "fs_write",
        "notebook_edit",
        "multi_edit",
        "multiedit",
        "write_to_file",
        "edit_file",
        "replace_in_file",
        "create_file",
        "delete_file",
    }
)
_PATCH_TOOLS = frozenset({"apply_patch"})

_PATH_KEYS = (
    "file_path",
    "filePath",
    "path",
    "Path",  # Antigravity camelCase / protojson
    "notebook_path",
    "absolute_path",
    "filename",
    "file",
    "target_file",
    "dir_path",
    "target_directory",
    "pattern",
    "glob",
    "glob_pattern",
)
# ``edits``: Claude MultiEdit / nested patch ops that carry path per entry.
_PATH_LIST_KEYS = ("paths", "files", "file_paths", "operations", "edits")
_COMMAND_KEYS = ("command", "CommandLine", "cmd", "commands", "script")
_PATCH_KEYS = ("input", "patch", "patch_text", "command", "diff", "content")
_INPUT_KEYS = (
    "tool_input",
    "toolInput",
    "toolArgs",
    "tool_args",
    "arguments",
    "parameters",
    "input",
    "args",  # Antigravity toolCall.args
)


@dataclass(frozen=True)
class NormalizedPretool:
    payloads: list[dict[str, Any]] = field(default_factory=list)
    rejection: dict[str, Any] | None = None


def _reject(rule_id: str, detail: str) -> dict[str, Any]:
    return {
        "permission": "deny",
        "user_message": f"Scope: {detail}",
        "agent_message": f"Scope fail-closed: {detail}.",
        "rule_id": rule_id,
        "reason": detail,
        "_profile_name": "unknown",
    }


def _dejson(value: Any) -> Any:
    """Re-parse JSON-stringified values (Cline extension parameters, Copilot toolArgs)."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text[0] not in '{["':
        return value
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return value
    return parsed if isinstance(parsed, (dict, list, str)) else value


def _envelope(raw: dict[str, Any]) -> tuple[str, Any]:
    # Antigravity uses camelCase toolCall; Devin/Cline use tool_call.
    tool_call = raw.get("toolCall") if isinstance(raw.get("toolCall"), dict) else raw.get("tool_call")
    if isinstance(tool_call, dict):
        inner = tool_call.get("args")
        if inner is None:
            inner = tool_call.get("input")
        return str(tool_call.get("name") or ""), _dejson(inner)
    pre = raw.get("preToolUse")
    if isinstance(pre, dict):
        params = pre.get("parameters")
        if isinstance(params, dict):
            params = {key: _dejson(val) for key, val in params.items()}
        return str(pre.get("toolName") or ""), _dejson(params)
    name = str(raw.get("tool_name") or raw.get("toolName") or raw.get("name") or "")
    for key in _INPUT_KEYS:
        if raw.get(key) is not None:
            return name, _dejson(raw[key])
    return name, {}


def tool_kind(name: str) -> str:
    key = name.strip().lower()
    if key in _PATCH_TOOLS:
        return "patch"
    if key in _SHELL_TOOLS:
        return "shell"
    if key in _READ_TOOLS:
        return "read"
    if key in _WRITE_TOOLS:
        return "write"
    if any(token in key for token in ("shell", "bash", "exec")):
        return "shell"
    if any(token in key for token in ("write", "edit", "create", "delete", "replace")):
        return "write"
    if any(token in key for token in ("read", "view")):
        return "read"
    return "other"


def _command_texts(value: Any) -> list[str]:
    value = _dejson(value)
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            item = _dejson(item)
            if isinstance(item, dict):
                head = item.get("command") or item.get("cmd")
                if isinstance(head, str) and head.strip():
                    args = _dejson(item.get("args") or [])
                    tail = [str(a) for a in args] if isinstance(args, list) else []
                    out.append(" ".join([head, *tail]))
            else:
                out.extend(_command_texts(item))
        return out
    if isinstance(value, dict):
        for key in _COMMAND_KEYS:
            if key in value:
                return _command_texts(value[key])
    return []


def collect_commands(tool_input: Any) -> list[str]:
    return _command_texts(tool_input)


def _path_texts(value: Any) -> list[str]:
    value = _dejson(value)
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            out.extend(_path_texts(item))
        return out
    if isinstance(value, dict):
        out = []
        for key in _PATH_KEYS:
            if key in value:
                out.extend(_path_texts(value[key]))
        return out
    return []


_GLOB_PATH_KEYS = frozenset({"pattern", "glob", "glob_pattern"})


def _normalize_path_candidate(raw: str, *, from_glob_key: bool) -> list[str]:
    """Keep concrete paths; collapse glob patterns to a non-meta prefix + raw."""
    text = raw.strip()
    if not text:
        return []
    if from_glob_key or any(ch in text for ch in "*?[{"):
        from scope.core.shell_paths import concrete_prefix_from_glob

        prefix = concrete_prefix_from_glob(text)
        out: list[str] = []
        if prefix:
            out.append(prefix)
        if text not in out:
            out.append(text)
        return out
    return [text]


def collect_paths(tool_input: Any) -> list[str]:
    tool_input = _dejson(tool_input)
    if isinstance(tool_input, str):
        return _normalize_path_candidate(tool_input, from_glob_key=False)
    if not isinstance(tool_input, dict):
        out: list[str] = []
        for item in _path_texts(tool_input):
            out.extend(_normalize_path_candidate(item, from_glob_key=False))
        return out
    out = []
    for key in _PATH_KEYS:
        if key in tool_input:
            for item in _path_texts(tool_input[key]):
                out.extend(
                    _normalize_path_candidate(item, from_glob_key=key in _GLOB_PATH_KEYS)
                )
    for key in _PATH_LIST_KEYS:
        if key in tool_input:
            for item in _path_texts(tool_input[key]):
                out.extend(_normalize_path_candidate(item, from_glob_key=False))
    # De-dupe while preserving order.
    seen: set[str] = set()
    unique: list[str] = []
    for item in out:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _patch_text(tool_input: Any) -> str:
    tool_input = _dejson(tool_input)
    if isinstance(tool_input, str):
        return tool_input
    if isinstance(tool_input, dict):
        for key in _PATCH_KEYS:
            val = _dejson(tool_input.get(key))
            if isinstance(val, str) and val.strip():
                return val
    return ""


def _base_payload(raw: dict[str, Any], tool_name: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "command": "",
        "file_path": "",
        "action": "",
        "cwd": raw.get("cwd") or raw.get("CWD"),
    }
    roots = (
        raw.get("workspace_roots")
        or raw.get("workspaceRoots")
        or raw.get("workspacePaths")  # Antigravity
    )
    if roots is not None:
        out["workspace_roots"] = roots
    else:
        for env_key in PROJECT_DIR_ENV_VARS:
            env_val = os.environ.get(env_key)
            if env_val:
                out["workspace_roots"] = [env_val]
                break
    return out


def normalize_pretool(raw: dict[str, Any]) -> NormalizedPretool:
    tool_name, tool_input = _envelope(raw)
    kind = tool_kind(tool_name)
    base = _base_payload(raw, tool_name)
    payloads: list[dict[str, Any]] = []

    if kind == "shell":
        commands = collect_commands(tool_input)
        if not commands:
            return NormalizedPretool(
                rejection=_reject("hook.shell_unparseable", "could not read the shell command")
            )
        payloads = [{**base, "command": cmd} for cmd in commands]
    elif kind == "patch":
        paths = extract_apply_patch_paths(_patch_text(tool_input))
        if paths is None:
            return NormalizedPretool(
                rejection=_reject(
                    "hook.apply_patch_unparseable", "could not parse apply_patch targets"
                )
            )
        cwd_raw = base.get("cwd")
        cwd = Path(str(cwd_raw)) if cwd_raw else None
        payloads = [
            {**base, "file_path": str(resolve_patch_path(p, cwd=cwd)), "action": "write"}
            for p in paths
        ]
    elif kind in {"read", "write"}:
        paths = collect_paths(tool_input)
        if not paths and kind == "write":
            return NormalizedPretool(
                rejection=_reject("hook.path_unparseable", "could not read the write target")
            )
        action = "write" if kind == "write" else "read"
        payloads = [{**base, "file_path": p, "action": action} for p in paths] or [base]
    else:
        paths = collect_paths(tool_input)
        commands = collect_commands(tool_input) if isinstance(tool_input, dict) else []
        payloads = [{**base, "command": c} for c in commands]
        payloads += [{**base, "file_path": p, "action": "read"} for p in paths]
        payloads = payloads or [base]

    return NormalizedPretool(payloads=payloads)


def evaluate_pretool(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (policy result, the payload that decided it)."""
    from scope.adapters.policy_hook import evaluate_policy_payload

    plan = normalize_pretool(raw)
    if plan.rejection is not None:
        return plan.rejection, plan.payloads[0] if plan.payloads else {}
    decided: tuple[dict[str, Any], dict[str, Any]] | None = None
    for payload in plan.payloads:
        result = evaluate_policy_payload(payload)
        if result.get("permission") == "deny":
            return result, payload
        decided = (result, payload)
    assert decided is not None
    return decided
