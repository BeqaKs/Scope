"""Codex 0.173 apply_patch payload parsing + guard policy."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.codex.apply_patch import (
    extract_apply_patch_paths,
    is_apply_patch_tool,
)
from scope.adapters.codex.guard import evaluate as codex_evaluate
from scope.adapters.codex.hooks_merge import SCOPE_MATCHER, merge_hooks
from scope.cli.main import app

FIXTURES = Path(__file__).parent / "fixtures" / "codex_0_173"
runner = CliRunner()


def test_matcher_covers_apply_patch_aliases() -> None:
    assert "apply_patch" in SCOPE_MATCHER
    assert "Edit" in SCOPE_MATCHER
    assert "Write" in SCOPE_MATCHER
    doc = merge_hooks(None, guard_command="/tmp/run_codex_guard")
    assert doc["hooks"]["PreToolUse"][0]["matcher"] == SCOPE_MATCHER
    assert doc["hooks"]["PreToolUse"][0]["hooks"][0]["statusMessage"] == "Scope guard"


def test_extract_paths_add_update_delete_move() -> None:
    patch = (
        "*** Begin Patch\n"
        "*** Add File: notes.txt\n+hello\n"
        "*** Delete File: old.txt\n"
        "*** Update File: src/a.py\n"
        "*** Move to: src/b.py\n"
        "@@\n-x\n+y\n"
        "*** End Patch\n"
    )
    paths = extract_apply_patch_paths(patch)
    assert paths == ["notes.txt", "old.txt", "src/a.py", "src/b.py"]


def test_extract_fail_closed_on_garbage() -> None:
    assert extract_apply_patch_paths("") is None
    assert extract_apply_patch_paths("echo hi") is None
    assert extract_apply_patch_paths("*** Begin Patch\n*** End Patch\n") is None
    assert is_apply_patch_tool("apply_patch")
    assert is_apply_patch_tool("Edit")
    assert not is_apply_patch_tool("Bash")


def test_fixture_bash_exec_denies_sensitive_read(fake_home: Path) -> None:
    ws = fake_home / "proj"
    ws.mkdir()
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0

    payload = json.loads((FIXTURES / "pretooluse_bash_exec.json").read_text(encoding="utf-8"))
    payload["cwd"] = str(ws)
    payload["workspace_roots"] = [str(ws)]
    # Fixture command names a private key (D090 shell.secret_read).
    (fake_home / ".ssh").mkdir(parents=True)
    (fake_home / ".ssh" / "id_rsa").write_text("SECRET\n", encoding="utf-8")

    result = codex_evaluate(payload)
    assert result.get("permission") == "deny"
    assert result.get("rule_id") == "shell.secret_read"


def test_fixture_apply_patch_allows_in_workspace(fake_home: Path) -> None:
    ws = fake_home / "proj"
    ws.mkdir()
    (ws / "src").mkdir()
    (ws / "src" / "app.ts").write_text("old\n", encoding="utf-8")
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0

    payload = json.loads(
        (FIXTURES / "pretooluse_apply_patch_update.json").read_text(encoding="utf-8")
    )
    payload["cwd"] = str(ws)
    payload["workspace_roots"] = [str(ws)]
    result = codex_evaluate(payload)
    assert result.get("permission") != "deny"


def test_fixture_apply_patch_denies_outside_and_sensitive(fake_home: Path) -> None:
    ws = fake_home / "proj"
    ws.mkdir()
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0

    outside = fake_home / "outside.txt"
    patch = (
        "*** Begin Patch\n"
        f"*** Add File: {outside}\n+secret\n"
        "*** End Patch\n"
    )
    result = codex_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "apply_patch",
            "tool_input": {"command": patch},
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    assert result.get("permission") == "deny"

    ssh = fake_home / ".ssh" / "authorized_keys"
    ssh.parent.mkdir(parents=True)
    patch2 = (
        "*** Begin Patch\n"
        f"*** Update File: {ssh}\n@@\n-a\n+b\n"
        "*** End Patch\n"
    )
    result2 = codex_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "apply_patch",
            "tool_input": {"command": patch2},
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    assert result2.get("permission") == "deny"


def test_unparseable_apply_patch_fail_closed(fake_home: Path) -> None:
    ws = fake_home / "proj"
    ws.mkdir()
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    result = codex_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "apply_patch",
            "tool_input": {"command": "not a patch"},
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    assert result.get("permission") == "deny"
    assert result.get("rule_id") == "hook.apply_patch_unparseable"


def test_multi_path_fixture_extract(fake_home: Path) -> None:
    payload = json.loads(
        (FIXTURES / "pretooluse_apply_patch_multi.json").read_text(encoding="utf-8")
    )
    paths = extract_apply_patch_paths(payload["tool_input"]["command"])
    assert paths == ["notes.txt", "old.txt", "src/a.py", "src/b.py"]
