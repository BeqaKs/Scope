"""D027: refuse HOME / unsafe workspaces; pick roots before cwd."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.guard import evaluate
from scope.adapters.cursor.wrap_shell import select_hook_workspace
from scope.cli.main import app
from scope.core.workspace_sanity import is_unsafe_workspace, UNSAFE_WORKSPACE_RULE

runner = CliRunner()


def test_home_and_root_are_unsafe(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    proj = home / "proj"
    proj.mkdir()
    assert is_unsafe_workspace("/", home=home)[0]
    assert is_unsafe_workspace(home, home=home)[0]
    assert is_unsafe_workspace(tmp_path, home=home)[0]  # ancestor of HOME
    assert is_unsafe_workspace("/tmp", home=home)[0]
    assert is_unsafe_workspace(home / ".ssh", home=home)[0]
    assert is_unsafe_workspace(home / "Desktop", home=home)[0]
    assert not is_unsafe_workspace(proj, home=home)[0]


def test_select_roots_before_cwd_never_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    proj = home / "proj"
    home.mkdir()
    proj.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WORKSPACE", raising=False)
    monkeypatch.delenv("CURSOR_PROJECT_DIR", raising=False)
    monkeypatch.chdir(home)

    ws, src = select_hook_workspace(
        {"workspace_roots": [str(proj)], "cwd": str(home)},
        home=home,
    )
    assert ws == proj.resolve()
    assert src == "workspace_roots"

    ws2, src2 = select_hook_workspace(
        {"workspace_roots": [str(home)], "cwd": str(home)},
        home=home,
    )
    assert ws2 is None
    assert src2 == "none"


def test_hook_roots_home_denies_without_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WORKSPACE", raising=False)
    monkeypatch.setenv("SCOPE_WRAP", "1")
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.chdir(home)

    out = evaluate(
        {
            "command": "echo hi",
            "hook_event_name": "beforeShellExecution",
            "workspace_roots": [str(home)],
            "cwd": str(home),
        }
    )
    assert out["permission"] == "deny"
    assert out.get("rule_id") == UNSAFE_WORKSPACE_RULE
    msg = str(out.get("agent_message") or "") + str(out.get("user_message") or "")
    assert "re-issue this exact command" not in msg
    assert "whole home" in msg.lower() or "project folder" in msg.lower()


def test_hook_roots_proj_cwd_home_uses_proj(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    proj = home / "scope-cursor-test"
    home.mkdir()
    proj.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WORKSPACE", raising=False)
    monkeypatch.setenv("SCOPE_WRAP", "1")
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.chdir(home)

    deny = evaluate(
        {
            "command": "echo hi",
            "hook_event_name": "beforeShellExecution",
            "workspace_roots": [str(proj)],
            "cwd": str(home),
        }
    )
    assert deny["permission"] == "deny"
    assert deny.get("rule_id") == "shell.require_scope_run"
    hint = str(deny.get("agent_message") or "")
    assert "re-issue this exact command" in hint
    assert str(proj.resolve()) in hint
    assert f"-w {home.resolve()}" not in hint.replace(str(proj.resolve()), "")


def test_scope_run_refuses_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)
    result = runner.invoke(app, ["run", "-w", str(home), "--", "echo", "hi"])
    assert result.exit_code != 0
    assert "whole home" in (result.stdout + result.stderr).lower() or "project folder" in (
        result.stdout + result.stderr
    ).lower()
