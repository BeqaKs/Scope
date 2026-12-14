"""D091: bare shell / relative tools deny when cwd or workspace is protected.

Live bug: Antigravity with workspacePaths=~/NAMS allowed ``ls -la`` because no
path token was scored against the protect rule. Commands with no explicit path
operate on cwd; session locations must be checked for every adapter.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from scope.adapters.antigravity.guard import evaluate as antigravity_evaluate
from scope.adapters.claude_code.guard import evaluate as claude_evaluate
from scope.adapters.cline.guard import evaluate as cline_evaluate
from scope.adapters.codex.guard import evaluate as codex_evaluate
from scope.adapters.copilot.guard import evaluate as copilot_evaluate
from scope.adapters.cursor.guard import evaluate as cursor_evaluate
from scope.adapters.devin.guard import evaluate as devin_evaluate
from scope.adapters.gemini_cli.guard import evaluate as gemini_evaluate
from scope.adapters.kiro.guard import evaluate as kiro_evaluate
from scope.cli.main import app
from scope.config.rules import RULE_ID_BLOCK

runner = CliRunner()

_DENY = {RULE_ID_BLOCK, "fs.custom_protected", "fs.protected"}


def _cursor_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "beforeShellExecution",
        "command": cmd,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _cursor_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "beforeReadFile",
        "file_path": path,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _claude_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _claude_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Read",
        "tool_input": {"file_path": path},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _gemini_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "run_shell_command",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _gemini_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "read_file",
        "tool_input": {"file_path": path},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _gemini_list(path: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "list_directory",
        "tool_input": {"dir_path": path},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _copilot_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "sessionId": "s",
        "timestamp": 1,
        "cwd": str(ws),
        "toolName": "bash",
        "toolArgs": json.dumps({"command": cmd}),
    }


def _copilot_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "sessionId": "s",
        "timestamp": 1,
        "cwd": str(ws),
        "toolName": "view",
        "toolArgs": json.dumps({"path": path}),
    }


def _cline_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "tool_call": {"name": "run_commands", "input": {"commands": [cmd]}},
        "workspaceRoots": [str(ws)],
        "cwd": str(ws),
    }


def _cline_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "tool_call": {"name": "read_files", "input": {"path": path}},
        "workspaceRoots": [str(ws)],
        "cwd": str(ws),
    }


def _kiro_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "execute_bash",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
    }


def _kiro_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "read",
        "tool_input": {"path": path},
        "cwd": str(ws),
    }


def _devin_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "exec",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
    }


def _devin_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "read",
        "tool_input": {"path": path},
        "cwd": str(ws),
    }


def _agy_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "t1",
            "name": "run_command",
            "args": {"CommandLine": cmd},
        },
        "cwd": str(ws),
        "workspacePaths": [str(ws)],
    }


def _agy_read(path: str, ws: Path) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {"id": "t1", "name": "read_file", "args": {"Path": path}},
        "cwd": str(ws),
        "workspacePaths": [str(ws)],
    }


_ADAPTERS = {
    "cursor": (cursor_evaluate, _cursor_shell, _cursor_read),
    "claude_code": (claude_evaluate, _claude_shell, _claude_read),
    "codex": (codex_evaluate, _claude_shell, _claude_read),
    "gemini_cli": (gemini_evaluate, _gemini_shell, _gemini_read),
    "copilot": (copilot_evaluate, _copilot_shell, _copilot_read),
    "cline": (cline_evaluate, _cline_shell, _cline_read),
    "kiro": (kiro_evaluate, _kiro_shell, _kiro_read),
    "devin": (devin_evaluate, _devin_shell, _devin_read),
    "antigravity": (antigravity_evaluate, _agy_shell, _agy_read),
}

_BARE_CMDS = ("ls -la", "cat *", "rm -rf *", "find .", "git status", "du", "grep -r foo .")


@pytest.fixture
def protect_tree(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    vault = fake_home / "NAMS"
    vault.mkdir()
    (vault / "secret.txt").write_text("keep\n", encoding="utf-8")
    sub = vault / "subdir"
    sub.mkdir()
    (sub / "nested.txt").write_text("n\n", encoding="utf-8")
    proj = fake_home / "proj"
    proj.mkdir()
    (proj / "ok.txt").write_text("safe\n", encoding="utf-8")
    (fake_home / ".scope" / "logs").mkdir(parents=True, exist_ok=True)
    assert runner.invoke(app, ["protect", str(vault), "--name", "NAMS"]).exit_code == 0
    return vault, sub, proj


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _BARE_CMDS)
@pytest.mark.parametrize("where", ["vault", "subdir"])
def test_bare_shell_denied_in_protected_cwd(
    protect_tree: tuple[Path, Path, Path],
    adapter: str,
    cmd: str,
    where: str,
) -> None:
    vault, sub, _proj = protect_tree
    cwd = vault if where == "vault" else sub
    evaluate, shell_payload, _read = _ADAPTERS[adapter]
    result = evaluate(shell_payload(cmd, cwd))
    assert result.get("permission") == "deny", (adapter, cmd, where, result)
    assert result.get("rule_id") in _DENY, (adapter, cmd, where, result)
    assert "NAMS" in str(result.get("reason") or "") or "protected" in str(
        result.get("reason") or ""
    ).lower()


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
def test_bare_shell_allowed_in_normal_workspace(
    protect_tree: tuple[Path, Path, Path], adapter: str
) -> None:
    _vault, _sub, proj = protect_tree
    evaluate, shell_payload, _read = _ADAPTERS[adapter]
    result = evaluate(shell_payload("ls -la", proj))
    assert result.get("permission") == "allow", (adapter, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("where", ["vault", "subdir"])
def test_native_relative_read_denied(
    protect_tree: tuple[Path, Path, Path], adapter: str, where: str
) -> None:
    vault, sub, _proj = protect_tree
    cwd = vault if where == "vault" else sub
    name = "secret.txt" if where == "vault" else "nested.txt"
    evaluate, _shell, read_payload = _ADAPTERS[adapter]
    result = evaluate(read_payload(name, cwd))
    assert result.get("permission") == "deny", (adapter, where, result)
    assert result.get("rule_id") in _DENY, (adapter, where, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
def test_native_read_allowed_in_project(
    protect_tree: tuple[Path, Path, Path], adapter: str
) -> None:
    _vault, _sub, proj = protect_tree
    evaluate, _shell, read_payload = _ADAPTERS[adapter]
    result = evaluate(read_payload(str(proj / "ok.txt"), proj))
    assert result.get("permission") == "allow", (adapter, result)


def test_gemini_list_cwd_denied(protect_tree: tuple[Path, Path, Path]) -> None:
    vault, _sub, _proj = protect_tree
    result = gemini_evaluate(_gemini_list(".", vault))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in _DENY, result


def test_lowercase_variant_casefold(
    protect_tree: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """APFS case-insensitivity: ~/nams must match a protect rule for ~/NAMS."""
    vault, _sub, _proj = protect_tree
    monkeypatch.setattr("scope.config.rules._casefold_enabled", lambda: True)
    # String-only case variant (no second directory) — mirrors APFS lookup.
    lower = Path(str(vault).replace("NAMS", "nams"))
    result = antigravity_evaluate(_agy_shell("ls -la", lower))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in _DENY, result
