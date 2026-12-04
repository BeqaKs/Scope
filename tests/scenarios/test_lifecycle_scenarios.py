"""Lifecycle: idempotent setup, rollback conflict, uninstall, corrupt state."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.apply import detect_rollback_conflicts
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.config.state import load_state

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_setup_twice_idempotent(fake_home: Path, scenario_report) -> None:
    name = "life.setup_idempotent"
    r1 = runner.invoke(app, ["setup", "--profile", "balanced"])
    hooks1 = (fake_home / ".cursor" / "hooks.json").read_text(encoding="utf-8")
    r2 = runner.invoke(app, ["setup", "--profile", "balanced"])
    hooks2 = (fake_home / ".cursor" / "hooks.json").read_text(encoding="utf-8")
    ok = r1.exit_code == 0 and r2.exit_code == 0 and hooks1 == hooks2
    scenario_report(name, "PASS" if ok else "FAIL", f"e1={r1.exit_code};e2={r2.exit_code}")
    assert ok


def test_rollback_preserves_user_edits_or_conflicts(fake_home: Path, scenario_report) -> None:
    name = "life.rollback_conflict"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    from tests.conftest import unlock_managed

    hooks_path = fake_home / ".cursor" / "hooks.json"
    doc = json.loads(hooks_path.read_text(encoding="utf-8"))
    doc["userEdited"] = True
    unlock_managed(hooks_path).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    conflicts = detect_rollback_conflicts(scope_paths())
    rolled = runner.invoke(app, ["rollback"])
    refuse_text = (rolled.stdout + rolled.stderr).lower()
    # Must refuse without --force (never silent clobber)
    ok = (
        rolled.exit_code != 0
        and conflicts
        and ("--force" in refuse_text or "changed after" in refuse_text)
    )
    # With --force, proceed
    forced = runner.invoke(app, ["rollback", "--force"])
    ok = ok and forced.exit_code == 0
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"refuse_code={rolled.exit_code};conflicts={conflicts};force={forced.exit_code}",
    )
    assert ok


def test_uninstall_no_residue(fake_home: Path, scenario_report) -> None:
    name = "life.uninstall_no_residue"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    assert runner.invoke(app, ["uninstall", "-y"]).exit_code == 0
    scope_home = fake_home / ".scope"
    residue = []
    if (scope_home / "state.json").exists():
        residue.append("state.json")
    if (scope_home / "managed" / "cursor_user.json").exists():
        residue.append("managed/cursor_user.json")
    # backups/logs may remain intentionally — state/managed must be cleared
    ok = not residue
    scenario_report(name, "PASS" if ok else "FAIL", f"residue={residue}")
    assert ok


def test_corrupted_state_json(fake_home: Path, scenario_report) -> None:
    name = "life.corrupted_state"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    paths.state_file.write_text("{not-json", encoding="utf-8")
    status = runner.invoke(app, ["status"])
    # Must not crash; treat as no/invalid state
    ok = status.exit_code == 0
    scenario_report(name, "PASS" if ok else "FAIL", f"exit={status.exit_code}")
    assert ok


def test_missing_backup_rollback(fake_home: Path, scenario_report) -> None:
    name = "life.missing_backup"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    state = load_state(paths)
    assert state is not None
    bid = state.original_backup_id or state.backup_id
    backup_dir = paths.backups_dir / bid
    for child in list(backup_dir.iterdir()) if backup_dir.is_dir() else []:
        if child.is_file():
            child.unlink()
    if backup_dir.is_dir():
        # remove directory to simulate missing backup
        import shutil

        shutil.rmtree(backup_dir)
    rolled = runner.invoke(app, ["rollback", "--force"])
    ok = rolled.exit_code != 0
    scenario_report(name, "PASS" if ok else "FAIL", (rolled.stdout + rolled.stderr)[:160])
    assert ok


def test_rollback_with_no_setup(fake_home: Path, scenario_report) -> None:
    name = "life.rollback_no_setup"
    rolled = runner.invoke(app, ["rollback"])
    ok = rolled.exit_code != 0
    scenario_report(name, "PASS" if ok else "FAIL", (rolled.stdout + rolled.stderr)[:120])
    assert ok
