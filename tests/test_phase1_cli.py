"""Phase 1 integration: fake HOME only — never the lab user's real ~/.cursor."""

from __future__ import annotations

import json
import os
from pathlib import Path

from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths


runner = CliRunner()


def _fake_env(tmp_path: Path, monkeypatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    # Ensure child processes / libraries see the fake home
    os.environ["HOME"] = str(home)
    return home


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in (
        "setup",
        "status",
        "profile",
        "rollback",
        "uninstall",
        "run",
        "verify",
        "activity",
        "doctor",
        "report",
    ):
        assert name in result.stdout


def test_setup_status_rollback_round_trip(tmp_path: Path, monkeypatch) -> None:
    home = _fake_env(tmp_path, monkeypatch)
    cursor = home / ".cursor"
    cursor.mkdir()
    original_hooks = {
        "version": 1,
        "hooks": {"sessionStart": [{"command": "./keep-me.sh"}]},
    }
    (cursor / "hooks.json").write_text(json.dumps(original_hooks, indent=2) + "\n", encoding="utf-8")
    (cursor / "sandbox.json").write_text('{"type":"workspace_readwrite","customUserKey":true}\n', encoding="utf-8")

    result = runner.invoke(app, ["setup"])
    assert result.exit_code == 0, result.stdout + result.stderr
    assert "balanced" in result.stdout.lower()

    hooks = json.loads((cursor / "hooks.json").read_text(encoding="utf-8"))
    assert any("keep-me.sh" in str(e.get("command")) for e in hooks["hooks"]["sessionStart"])
    assert "beforeShellExecution" in hooks["hooks"]
    sandbox = json.loads((cursor / "sandbox.json").read_text(encoding="utf-8"))
    assert sandbox.get("customUserKey") is True
    assert "_scopeManaged" not in sandbox
    assert "_scopeManagedKeys" not in sandbox
    managed = json.loads((home / ".scope" / "managed" / "cursor_user.json").read_text(encoding="utf-8"))
    assert "type" in managed.get("sandbox_keys", [])

    paths = scope_paths()
    assert paths.state_file.is_file()

    # Coverage labels live in the verbose matrix / --json (dashboard is human-first).
    status = runner.invoke(app, ["status", "-v"])
    assert status.exit_code == 0, status.stdout
    assert "configured-unverified" in status.stdout
    assert "advisory" in status.stdout
    # Honesty: without session probes, OS capability rows must not claim enforced-verified.
    # (The legend line still lists the label name — ignore that.)
    body_lines = [
        ln for ln in status.stdout.splitlines() if not ln.strip().startswith("Labels:")
    ]
    assert not any(
        ln.strip().startswith("OS FS boundary") and "enforced-verified" in ln for ln in body_lines
    )
    assert not any(
        ln.strip().startswith("Network deny") and "enforced-verified" in ln for ln in body_lines
    )

    # Switch profile — must keep original_backup_id
    switched = runner.invoke(app, ["profile", "strict"])
    assert switched.exit_code == 0, switched.stdout + switched.stderr
    state = json.loads(paths.state_file.read_text(encoding="utf-8"))
    assert state["profile"] == "strict"
    assert state["original_backup_id"]

    rolled = runner.invoke(app, ["rollback"])
    assert rolled.exit_code == 0, rolled.stdout + rolled.stderr
    restored_hooks = json.loads((cursor / "hooks.json").read_text(encoding="utf-8"))
    assert restored_hooks["hooks"]["sessionStart"][0]["command"] == "./keep-me.sh"
    assert "beforeShellExecution" not in restored_hooks.get("hooks", {})
    restored_sandbox = json.loads((cursor / "sandbox.json").read_text(encoding="utf-8"))
    assert restored_sandbox.get("customUserKey") is True
    assert "_scopeManaged" not in restored_sandbox
    assert not paths.state_file.is_file()
    assert not (home / ".scope" / "managed" / "cursor_user.json").exists()


def test_setup_on_empty_cursor_then_uninstall_removes_created_files(tmp_path: Path, monkeypatch) -> None:
    home = _fake_env(tmp_path, monkeypatch)
    result = runner.invoke(app, ["setup", "--profile", "autonomous"])
    assert result.exit_code == 0, result.stdout + result.stderr
    cursor = home / ".cursor"
    assert (cursor / "hooks.json").is_file()

    uninstalled = runner.invoke(app, ["uninstall", "-y"])
    assert uninstalled.exit_code == 0, uninstalled.stdout + uninstalled.stderr
    # Files created by Scope (absent from empty backup) should be removed
    assert not (cursor / "hooks.json").exists()
    assert not (cursor / "sandbox.json").exists()
    paths = scope_paths()
    assert not paths.state_file.exists()


def test_never_uses_lab_real_cursor(tmp_path: Path, monkeypatch) -> None:
    """Guardrail: with HOME redirected, Scope must not write the real ~/.cursor."""
    home = _fake_env(tmp_path, monkeypatch)
    real_cursor = Path.home() / ".cursor"
    # Path.home() follows HOME env, so compare against a captured real path if needed.
    # We only assert writes land under the fake home.
    runner.invoke(app, ["setup"])
    fake_hooks = home / ".cursor" / "hooks.json"
    assert fake_hooks.is_file()
    # Content path must be under tmp_path
    assert str(fake_hooks.resolve()).startswith(str(tmp_path.resolve()))
