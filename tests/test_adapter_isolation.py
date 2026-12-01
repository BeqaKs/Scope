"""Phase 4 nits: adapter-neutral messages + setup/rollback isolation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.claude_code.guard import evaluate as claude_evaluate
from scope.adapters.cursor.guard import evaluate as cursor_evaluate
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.config.state import load_state
from scope.core.workspace_sanity import (
    UNSAFE_WORKSPACE_RULE,
    unsafe_workspace_hook_response,
    unsafe_workspace_message,
)

runner = CliRunner()


def _seed_all_configs(home: Path) -> tuple[Path, Path, Path]:
    cursor = home / ".cursor"
    cursor.mkdir(parents=True)
    hooks = cursor / "hooks.json"
    hooks.write_text('{"version":1,"hooks":{"sessionStart":[{"command":"./keep.sh"}]}}\n')

    claude = home / ".claude"
    claude.mkdir(parents=True)
    settings = claude / "settings.json"
    settings.write_text(json.dumps({"model": "keep-me", "permissions": {"deny": ["Bash(rm *)"]}}) + "\n")

    codex = home / ".codex"
    codex.mkdir(parents=True)
    config = codex / "config.toml"
    config.write_text('# keep\nsandbox_mode = "read-only"\napproval_policy = "on-request"\n')
    return hooks, settings, config


def test_unsafe_workspace_message_names_active_adapter() -> None:
    assert "Claude Code" in unsafe_workspace_message(adapter="claude_code")
    assert "Cursor" in unsafe_workspace_message(adapter="cursor")
    assert "Codex" in unsafe_workspace_message(adapter="codex")
    neutral = unsafe_workspace_message(adapter="")
    assert "your editor/agent" in neutral
    assert "Cursor" not in neutral


def test_claude_hook_home_deny_not_cursor_wording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_ADAPTER", "claude_code")
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.delenv("SCOPE_WRAP", raising=False)

    out = claude_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "echo hi"},
            "cwd": str(home),
            "workspace_roots": [str(home)],
        }
    )
    assert out["permission"] == "deny"
    assert out.get("rule_id") == UNSAFE_WORKSPACE_RULE
    blob = str(out.get("agent_message") or "") + str(out.get("user_message") or "")
    assert "Claude Code" in blob
    assert "Cursor" not in blob
    assert "re-issue this exact command" not in blob


def test_cursor_hook_still_names_cursor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_ADAPTER", "cursor")
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    out = cursor_evaluate(
        {
            "command": "echo hi",
            "hook_event_name": "beforeShellExecution",
            "workspace_roots": [str(home)],
            "cwd": str(home),
        }
    )
    blob = str(out.get("agent_message") or "") + str(out.get("user_message") or "")
    assert "Cursor" in blob
    assert "Claude Code" not in blob


def test_hook_response_helper_uses_adapter_kwarg() -> None:
    resp = unsafe_workspace_hook_response(detail="workspace is HOME", adapter="codex")
    assert "Codex" in resp["agent_message"]
    assert "Cursor" not in resp["agent_message"]


def test_setup_claude_leaves_cursor_and_codex_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    hooks, _settings, config = _seed_all_configs(home)
    cursor_bytes = hooks.read_bytes()
    codex_bytes = config.read_bytes()
    codex_listing = sorted(p.name for p in (home / ".codex").iterdir())
    cursor_listing = sorted(p.name for p in (home / ".cursor").iterdir())

    ws = home / "proj"
    ws.mkdir()
    r = runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    )
    assert r.exit_code == 0, r.stdout + r.stderr

    assert hooks.read_bytes() == cursor_bytes
    assert config.read_bytes() == codex_bytes
    assert sorted(p.name for p in (home / ".codex").iterdir()) == codex_listing
    assert sorted(p.name for p in (home / ".cursor").iterdir()) == cursor_listing
    # No new Codex hooks.json from Claude-only setup.
    assert not (home / ".codex" / "hooks.json").exists()

    state = load_state(scope_paths())
    assert state is not None
    assert set(state.adapters) == {"claude_code"}
    assert state.adapter == "claude_code"


def test_rollback_adapter_x_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    hooks, settings, config = _seed_all_configs(home)
    claude_orig = settings.read_bytes()
    ws = home / "proj"
    ws.mkdir()

    assert runner.invoke(app, ["setup", "--adapter", "cursor"]).exit_code == 0
    assert runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    ).exit_code == 0
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0

    cursor_after = hooks.read_bytes()
    codex_after = config.read_bytes()
    assert settings.read_bytes() != claude_orig

    r = runner.invoke(app, ["rollback", "--adapter", "claude-code"])
    assert r.exit_code == 0, r.stdout + r.stderr

    # Claude restored to pre-Scope; Cursor + Codex Scope installs remain.
    assert settings.read_bytes() == claude_orig
    assert hooks.read_bytes() == cursor_after
    assert config.read_bytes() == codex_after

    state = load_state(scope_paths())
    assert state is not None
    assert "claude_code" not in state.adapters
    assert "cursor" in state.adapters
    assert "codex" in state.adapters


def test_plain_rollback_restores_all_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    hooks, settings, config = _seed_all_configs(home)
    cursor_orig = hooks.read_bytes()
    claude_orig = settings.read_bytes()
    codex_orig = config.read_bytes()
    ws = home / "proj"
    ws.mkdir()

    assert runner.invoke(app, ["setup", "--adapter", "cursor"]).exit_code == 0
    assert runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    ).exit_code == 0
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0

    r = runner.invoke(app, ["rollback"])  # no --adapter → all
    assert r.exit_code == 0, r.stdout + r.stderr
    assert hooks.read_bytes() == cursor_orig
    assert settings.read_bytes() == claude_orig
    assert config.read_bytes() == codex_orig
    assert load_state(scope_paths()) is None
