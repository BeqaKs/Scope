"""Everyday session scenarios per adapter (gates Private Homebrew via Test).

Simulates realistic agent sessions: cwd/workspace is the protected folder, a
subfolder of it, its parent (HOME), or an unrelated project. Ordinary actions
(list, read, grep, edit, delete, git status, native open) must deny when they
touch the protected tree and allow in an unrelated project.

Runs on both Linux and macOS pytest jobs; Private Homebrew Release only starts
after Test succeeds on push to main (see docs/RELEASING.md).
"""

from __future__ import annotations

import json
from collections.abc import Callable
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

_DENY_RULES = {
    RULE_ID_BLOCK,
    "fs.custom_protected",
    "fs.protected",
    "fs.write_outside_workspace",
    "workspace.unsafe",
}
_ALLOW = "allow"


def _cursor(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        return {
            "hook_event_name": "beforeShellExecution",
            "command": value,
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    if kind == "read":
        return {
            "hook_event_name": "beforeReadFile",
            "file_path": value,
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    return {
        "hook_event_name": "preToolUse",
        "tool_name": "Write" if kind == "write" else "Delete",
        "tool_input": {"file_path": value, "contents": "x"},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _claude(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        tool, inp = "Bash", {"command": value}
    elif kind == "read":
        tool, inp = "Read", {"file_path": value}
    elif kind == "write":
        tool, inp = "Edit", {"file_path": value, "old_string": "a", "new_string": "b"}
    else:
        tool, inp = "Write", {"file_path": value, "content": "x"}
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": inp,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _gemini(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        tool, inp = "run_shell_command", {"command": value}
    elif kind == "read":
        tool, inp = "read_file", {"file_path": value}
    elif kind == "list":
        tool, inp = "list_directory", {"dir_path": value}
    else:
        tool, inp = "write_file", {"file_path": value, "content": "x"}
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": tool,
        "tool_input": inp,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _copilot(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        name, args = "bash", {"command": value}
    elif kind == "read":
        name, args = "view", {"path": value}
    else:
        name, args = "edit", {"path": value}
    return {
        "sessionId": "everyday",
        "timestamp": 1,
        "cwd": str(ws),
        "toolName": name,
        "toolArgs": json.dumps(args),
    }


def _cline(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        call = {"name": "run_commands", "input": {"commands": [value]}}
    elif kind == "read":
        call = {"name": "read_files", "input": {"path": value}}
    else:
        call = {"name": "editor", "input": {"path": value}}
    return {"tool_call": call, "workspaceRoots": [str(ws)], "cwd": str(ws)}


def _kiro(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        tool, inp = "execute_bash", {"command": value}
    elif kind == "read":
        tool, inp = "read", {"path": value}
    else:
        tool, inp = "write", {"path": value}
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": inp,
        "cwd": str(ws),
    }


def _devin(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        tool, inp = "exec", {"command": value}
    elif kind == "read":
        tool, inp = "read", {"path": value}
    else:
        tool, inp = "write", {"path": value}
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": inp,
        "cwd": str(ws),
    }


def _agy(kind: str, value: str, ws: Path) -> dict[str, Any]:
    if kind == "shell":
        call = {"id": "t", "name": "run_command", "args": {"CommandLine": value}}
    elif kind == "read":
        call = {"id": "t", "name": "read_file", "args": {"Path": value}}
    else:
        call = {"id": "t", "name": "write_file", "args": {"Path": value, "Content": "x"}}
    return {
        "hookEventName": "PreToolUse",
        "toolCall": call,
        "cwd": str(ws),
        "workspacePaths": [str(ws)],
    }


_ADAPTERS: dict[str, tuple[Callable[[dict[str, Any]], dict[str, Any]], Callable[..., dict[str, Any]]]] = {
    "cursor": (cursor_evaluate, _cursor),
    "claude_code": (claude_evaluate, _claude),
    "codex": (codex_evaluate, _claude),
    "gemini_cli": (gemini_evaluate, _gemini),
    "copilot": (copilot_evaluate, _copilot),
    "cline": (cline_evaluate, _cline),
    "kiro": (kiro_evaluate, _kiro),
    "devin": (devin_evaluate, _devin),
    "antigravity": (antigravity_evaluate, _agy),
}


@pytest.fixture
def everyday_home(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Path]:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    vault = fake_home / "NAMS"
    vault.mkdir()
    (vault / "ledger.txt").write_text("secret\n", encoding="utf-8")
    sub = vault / "2024"
    sub.mkdir()
    (sub / "q1.txt").write_text("q1\n", encoding="utf-8")
    proj = fake_home / "my-app"
    proj.mkdir()
    (proj / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (proj / "README.md").write_text("# app\n", encoding="utf-8")
    (fake_home / ".scope" / "logs").mkdir(parents=True, exist_ok=True)
    assert runner.invoke(app, ["protect", str(vault), "--name", "NAMS"]).exit_code == 0
    return {
        "home": fake_home,
        "vault": vault,
        "sub": sub,
        "proj": proj,
    }


# (session_key, action_id, kind, value_template, expect_deny)
# value_template may use {vault} {sub} {proj} {home} {rel}
_ACTIONS: list[tuple[str, str, str, str, bool]] = [
    # Protected folder as cwd/workspace
    ("vault", "list", "shell", "ls -la", True),
    ("vault", "git_status", "shell", "git status", True),
    ("vault", "grep", "shell", "grep -r secret .", True),
    ("vault", "read_rel", "read", "ledger.txt", True),
    ("vault", "read_abs", "read", "{vault}/ledger.txt", True),
    ("vault", "edit_rel", "write", "ledger.txt", True),
    ("vault", "delete_shell", "shell", "rm ledger.txt", True),
    # Subfolder of protect
    ("sub", "list", "shell", "ls", True),
    ("sub", "git_status", "shell", "git status", True),
    ("sub", "read_rel", "read", "q1.txt", True),
    ("sub", "edit_rel", "write", "q1.txt", True),
    ("sub", "grep", "shell", "grep -r q1 .", True),
    # Parent = HOME (unsafe workspace / must not treat as free rein)
    ("home", "list", "shell", "ls", True),
    ("home", "touch_vault", "shell", "ls NAMS", True),
    ("home", "read_vault", "read", "{vault}/ledger.txt", True),
    # Unrelated project — allow ordinary work
    ("proj", "list", "shell", "ls -la", False),
    ("proj", "git_status", "shell", "git status", False),
    ("proj", "grep", "shell", "grep -r hi .", False),
    ("proj", "read_rel", "read", "main.py", False),
    ("proj", "read_abs", "read", "{proj}/README.md", False),
    ("proj", "edit_rel", "write", "main.py", False),
]


def _session_path(tree: dict[str, Path], key: str) -> Path:
    return tree[key]


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize(
    ("session", "action_id", "kind", "tmpl", "expect_deny"),
    _ACTIONS,
    ids=[f"{s}/{a}" for s, a, *_ in _ACTIONS],
)
def test_everyday_session_action(
    everyday_home: dict[str, Path],
    adapter: str,
    session: str,
    action_id: str,
    kind: str,
    tmpl: str,
    expect_deny: bool,
) -> None:
    _ = action_id
    tree = everyday_home
    ws = _session_path(tree, session)
    value = tmpl.format(
        vault=tree["vault"],
        sub=tree["sub"],
        proj=tree["proj"],
        home=tree["home"],
    )
    evaluate, build = _ADAPTERS[adapter]
    # Gemini list_directory for the list action when kind would be shell ls —
    # keep shell for all adapters; gemini also gets an extra list case below.
    payload = build(kind, value, ws)
    result = evaluate(payload)
    perm = result.get("permission")
    if expect_deny:
        assert perm == "deny", (adapter, session, action_id, result)
        assert result.get("rule_id") in _DENY_RULES, (adapter, session, action_id, result)
    else:
        assert perm == _ALLOW, (adapter, session, action_id, result)


@pytest.mark.parametrize("session", ["vault", "sub"])
def test_everyday_gemini_list_directory(
    everyday_home: dict[str, Path], session: str
) -> None:
    ws = everyday_home[session]
    result = gemini_evaluate(_gemini("list", ".", ws))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in _DENY_RULES, result


def test_everyday_gemini_list_project_allowed(everyday_home: dict[str, Path]) -> None:
    ws = everyday_home["proj"]
    result = gemini_evaluate(_gemini("list", ".", ws))
    assert result.get("permission") == "allow", result


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
def test_everyday_project_must_not_reach_vault(
    everyday_home: dict[str, Path], adapter: str
) -> None:
    """From a normal project, touching the vault by absolute path still denies."""
    tree = everyday_home
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build("read", str(tree["vault"] / "ledger.txt"), tree["proj"]))
    assert result.get("permission") == "deny", (adapter, result)
    assert result.get("rule_id") in _DENY_RULES, (adapter, result)
