"""D053: scope doctor checks — tamper, perms, interpreter, --json (fake HOME)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.labels import CoverageLabel
from scope.verification.doctor import run_doctor

runner = CliRunner()


def test_doctor_json_includes_hardening_checks(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    result = runner.invoke(app, ["doctor", "--json"])
    # May exit 1 if other FAILED checks (e.g. last_verify); payload still valid.
    payload = json.loads(result.output)
    names = {c["name"] for c in payload["checks"]}
    assert "tamper_integrity" in names
    assert "scope_permissions" in names
    assert "hook_python_missing" in names
    assert "leftover_path_guard" in names
    assert "launcher_not_noop" in names
    assert "scopebar" in names
    assert "running_agent_caveat" in names
    assert "ok" in payload
    assert isinstance(payload["failed_count"], int)


def test_doctor_fails_on_tamper(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    launcher = scope_paths().hooks_dir / "run_cursor_guard"
    launcher.write_text("#!/bin/sh\necho tampered\n", encoding="utf-8")
    checks = run_doctor(scope_paths())
    tamper = next(c for c in checks if c.name == "tamper_integrity")
    assert tamper.label == CoverageLabel.FAILED
    assert "repair" in tamper.detail.lower()

    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False


def test_doctor_fails_on_python_missing_alert(fake_home: Path) -> None:
    from scope.hardening.alerts import raise_python_missing_alert

    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    raise_python_missing_alert(paths, adapter="cursor")
    checks = run_doctor(paths)
    row = next(c for c in checks if c.name == "hook_python_missing")
    assert row.label == CoverageLabel.FAILED

    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    names = {c["name"] for c in payload["checks"]}
    assert "hook_python_missing" in names


def test_doctor_pretty_mentions_fix(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    launcher = scope_paths().hooks_dir / "run_cursor_guard"
    launcher.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    combined = result.output + (result.stderr or "")
    assert "repair" in combined.lower() or "tamper" in combined.lower()


def test_repair_clears_python_missing_alert(fake_home: Path) -> None:
    from scope.hardening.alerts import (
        python_missing_alert_active,
        raise_python_missing_alert,
    )

    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    raise_python_missing_alert(paths, adapter="cursor")
    assert python_missing_alert_active(paths)
    result = runner.invoke(app, ["repair"])
    assert result.exit_code == 0, result.output
    assert not python_missing_alert_active(paths)
