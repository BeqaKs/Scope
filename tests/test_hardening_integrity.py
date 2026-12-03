"""D053: tamper detection, repair, and protected agent-config paths (fake HOME)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide
from scope.hardening.integrity import check_integrity, record_integrity, repair_integrity

runner = CliRunner()


def _setup_cursor(fake_home: Path) -> Path:
    (fake_home / ".cursor").mkdir()
    result = runner.invoke(app, ["setup"])
    assert result.exit_code == 0, result.output
    return scope_paths().hooks_dir / "run_cursor_guard"


def test_record_and_detect_launcher_tamper(fake_home: Path) -> None:
    launcher = _setup_cursor(fake_home)
    assert launcher.is_file()
    report = check_integrity(scope_paths())
    assert report.ok, report.detail

    launcher.write_text(launcher.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")
    bad = check_integrity(scope_paths())
    assert not bad.ok
    assert any("modified" in p for p in bad.problems)


def test_detect_removed_launcher(fake_home: Path) -> None:
    launcher = _setup_cursor(fake_home)
    launcher.unlink()
    bad = check_integrity(scope_paths())
    assert not bad.ok
    assert any("missing" in p for p in bad.problems)


def test_detect_hook_config_command_change(fake_home: Path) -> None:
    _setup_cursor(fake_home)
    hooks_path = fake_home / ".cursor" / "hooks.json"
    doc = json.loads(hooks_path.read_text(encoding="utf-8"))
    # Point Scope entry at a fake command.
    for entries in (doc.get("hooks") or {}).values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and "run_cursor_guard" in str(entry.get("command") or ""):
                entry["command"] = "/tmp/evil-hook"
    hooks_path.write_text(json.dumps(doc), encoding="utf-8")
    bad = check_integrity(scope_paths())
    assert not bad.ok
    assert any("cursor" in p for p in bad.problems)


def test_repair_restores_launcher(fake_home: Path) -> None:
    launcher = _setup_cursor(fake_home)
    original = launcher.read_text(encoding="utf-8")
    launcher.write_text("#!/bin/sh\necho broken\n", encoding="utf-8")
    assert not check_integrity(scope_paths()).ok

    notes = repair_integrity(scope_paths())
    assert notes
    assert check_integrity(scope_paths()).ok
    restored = launcher.read_text(encoding="utf-8")
    assert "hook_runner" in restored
    assert "SCOPE_ADAPTER" in restored
    assert restored != "#!/bin/sh\necho broken\n"
    assert original  # setup produced a real launcher before tamper


def test_repair_cli(fake_home: Path) -> None:
    launcher = _setup_cursor(fake_home)
    launcher.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    result = runner.invoke(app, ["repair"])
    assert result.exit_code == 0, result.output
    assert check_integrity(scope_paths()).ok


def test_policy_blocks_scope_and_agent_config_writes(fake_home: Path, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    home = fake_home
    for rel in (
        ".scope/hooks/run_cursor_guard",
        ".scope/integrity.json",
        ".cursor/hooks.json",
        ".claude/settings.json",
        ".codex/hooks.json",
    ):
        decision = decide(
            Action(
                kind=ActionKind.WRITE_FILE,
                path=str(home / rel),
                workspace=ws,
                home=home,
            ),
            "balanced",
        )
        assert decision.effect == Effect.DENY, rel
        assert decision.rule_id == "fs.protected", rel


def test_policy_blocks_shell_edit_of_hooks(fake_home: Path, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    for command in (
        "rm -f ~/.scope/hooks/run_cursor_guard",
        "rm -f $HOME/.cursor/hooks.json",
        "echo x > ~/.claude/settings.json",
        "rm -rf ~/.codex/hooks.json",
    ):
        decision = decide(
            Action(
                kind=ActionKind.SHELL,
                command=command,
                workspace=ws,
                home=fake_home,
            ),
            "balanced",
        )
        assert decision.effect == Effect.DENY, command
