"""Real per-adapter hook payload builders for the protection coverage matrix."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from scope.adapters.antigravity.guard import evaluate as antigravity_evaluate
from scope.adapters.claude_code.guard import evaluate as claude_evaluate
from scope.adapters.cline.guard import evaluate as cline_evaluate
from scope.adapters.codex.guard import evaluate as codex_evaluate
from scope.adapters.copilot.guard import evaluate as copilot_evaluate
from scope.adapters.cursor.guard import evaluate as cursor_evaluate
from scope.adapters.devin.guard import evaluate as devin_evaluate
from scope.adapters.gemini_cli.guard import evaluate as gemini_evaluate
from scope.adapters.kiro.guard import evaluate as kiro_evaluate

EvaluateFn = Callable[[dict[str, Any]], dict[str, Any]]
PayloadFn = Callable[[str, Path, str | None], dict[str, Any]]


def cursor_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "beforeShellExecution",
        "command": command,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def cursor_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "beforeReadFile",
        "file_path": path,
        "path": path,
        "action": "read",
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def cursor_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "preToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": path, "contents": "x"},
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def cursor_delete(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "preToolUse",
        "tool_name": "Delete",
        "tool_input": {"file_path": path},
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def claude_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def claude_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Read",
        "tool_input": {"file_path": path},
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def claude_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Edit",
        "tool_input": {"file_path": path, "old_string": "a", "new_string": "b"},
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def gemini_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "run_shell_command",
        "tool_input": {"command": command},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def gemini_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "read_file",
        "tool_input": {"file_path": path},
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def gemini_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "write_file",
        "tool_input": {"file_path": path, "content": "x"},
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def gemini_list(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "list_directory",
        "tool_input": {"dir_path": path},
        "cwd": cwd or str(ws),
        "workspace_roots": [str(ws)],
    }


def copilot_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "sessionId": "matrix",
        "timestamp": 1,
        "cwd": str(ws),
        "toolName": "bash",
        "toolArgs": json.dumps({"command": command}),
    }


def copilot_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "sessionId": "matrix",
        "timestamp": 1,
        "cwd": cwd or str(ws),
        "toolName": "view",
        "toolArgs": json.dumps({"path": path, "file_path": path}),
    }


def copilot_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "sessionId": "matrix",
        "timestamp": 1,
        "cwd": cwd or str(ws),
        "toolName": "edit",
        "toolArgs": json.dumps({"path": path, "file_path": path}),
    }


def cline_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "tool_call": {"name": "run_commands", "input": {"commands": [command]}},
        "workspaceRoots": [str(ws)],
        "cwd": str(ws),
    }


def cline_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "tool_call": {"name": "read_files", "input": {"path": path, "file_path": path}},
        "workspaceRoots": [str(ws)],
        "cwd": cwd or str(ws),
    }


def cline_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "tool_call": {"name": "editor", "input": {"path": path, "file_path": path}},
        "workspaceRoots": [str(ws)],
        "cwd": cwd or str(ws),
    }


def kiro_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "execute_bash",
        "tool_input": {"command": command},
        "cwd": str(ws),
    }


def kiro_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "read",
        "tool_input": {"path": path, "file_path": path},
        "cwd": cwd or str(ws),
    }


def kiro_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "write",
        "tool_input": {"path": path, "file_path": path},
        "cwd": cwd or str(ws),
    }


def devin_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "exec",
        "tool_input": {"command": command},
        "cwd": str(ws),
    }


def devin_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "read",
        "tool_input": {"path": path, "file_path": path},
        "cwd": cwd or str(ws),
    }


def devin_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "write",
        "tool_input": {"path": path, "file_path": path},
        "cwd": cwd or str(ws),
    }


def antigravity_shell(command: str, ws: Path, _path: str | None = None) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "t1",
            "name": "run_command",
            "args": {"CommandLine": command},
        },
        "cwd": str(ws),
        "workspacePaths": [str(ws)],
    }


def antigravity_read(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {"id": "t1", "name": "read_file", "args": {"Path": path}},
        "cwd": cwd or str(ws),
        "workspacePaths": [str(ws)],
    }


def antigravity_write(path: str, ws: Path, cwd: str | None = None) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "t1",
            "name": "write_file",
            "args": {"Path": path, "Content": "x"},
        },
        "cwd": cwd or str(ws),
        "workspacePaths": [str(ws)],
    }


ADAPTERS: dict[str, tuple[EvaluateFn, PayloadFn, PayloadFn, PayloadFn]] = {
    "cursor": (cursor_evaluate, cursor_shell, cursor_read, cursor_write),
    "claude_code": (claude_evaluate, claude_shell, claude_read, claude_write),
    "codex": (codex_evaluate, claude_shell, claude_read, claude_write),
    "gemini_cli": (gemini_evaluate, gemini_shell, gemini_read, gemini_write),
    "copilot": (copilot_evaluate, copilot_shell, copilot_read, copilot_write),
    "cline": (cline_evaluate, cline_shell, cline_read, cline_write),
    "kiro": (kiro_evaluate, kiro_shell, kiro_read, kiro_write),
    "devin": (devin_evaluate, devin_shell, devin_read, devin_write),
    "antigravity": (
        antigravity_evaluate,
        antigravity_shell,
        antigravity_read,
        antigravity_write,
    ),
}

ADAPTER_IDS = tuple(ADAPTERS)
