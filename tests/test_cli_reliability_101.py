"""1.0.1 CLI reliability: status health, protect aliases, activity --since.

Fake HOME only — never touch the real user agent dirs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.activity.query import ActivitySinceError, parse_since, query_activity
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.config.rules import (
    add_protect_rule,
    canonicalize_protect_path,
    global_rules_path,
    load_mutable_rules,
    protect_path_alias_key,
    remove_protect_rule,
)
from scope.core.labels import CoverageLabel
from scope.verification.doctor import run_doctor
from scope.watch.protection import STATUS_CRITICAL_CHECKS, status_protection_snapshot

runner = CliRunner()


def _setup_cursor(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir(parents=True, exist_ok=True)
    result = runner.invoke(app, ["setup", "-y"])
    assert result.exit_code == 0, result.output


def test_status_fails_when_launcher_neutered(fake_home: Path) -> None:
    _setup_cursor(fake_home)
    launcher = fake_home / ".scope" / "hooks" / "run_cursor_guard"
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(0o755)

    snap = status_protection_snapshot(scope_paths())
    assert snap.install_unhealthy is True
    names = {c.name for c in snap.install_issues}
    assert names & {"launcher_not_noop", "tamper_integrity"}
    assert snap.unhealthy is True

    status = runner.invoke(app, ["status", "--json"])
    payload = json.loads(status.stdout)
    assert payload["ok"] is False
    assert payload["install_unhealthy"] is True
    assert status.exit_code == 1

    pretty = runner.invoke(app, ["status"])
    assert pretty.exit_code == 1
    assert "SHIELD DOWN" in pretty.stdout or "Install unhealthy" in pretty.stdout


def test_status_fails_on_invalid_custom_rules(fake_home: Path) -> None:
    _setup_cursor(fake_home)
    rules = fake_home / ".scope" / "rules.toml"
    rules.write_text("[[protect]] broken\n", encoding="utf-8")

    doctor = {c.name: c for c in run_doctor(scope_paths(), live_hooks=False)}
    assert doctor["custom_rules"].label == CoverageLabel.FAILED

    snap = status_protection_snapshot(scope_paths())
    assert snap.install_unhealthy is True
    assert any(c.name == "custom_rules" for c in snap.install_issues)

    status = runner.invoke(app, ["status", "--json"])
    payload = json.loads(status.stdout)
    assert payload["ok"] is False
    assert status.exit_code == 1


def test_status_fails_on_stale_runtime_stamp(fake_home: Path) -> None:
    _setup_cursor(fake_home)
    stamp = fake_home / ".scope" / "runtime" / ".scope-runtime.json"
    data = json.loads(stamp.read_text(encoding="utf-8"))
    data["scope_version"] = "0.9.0"
    stamp.write_text(json.dumps(data), encoding="utf-8")

    doctor = {c.name: c for c in run_doctor(scope_paths(), live_hooks=False)}
    assert doctor["runtime_source"].label == CoverageLabel.FAILED

    snap = status_protection_snapshot(scope_paths())
    assert snap.install_unhealthy is True
    assert any(c.name == "runtime_source" for c in snap.install_issues)

    status = runner.invoke(app, ["status", "--json"])
    assert json.loads(status.stdout)["ok"] is False
    assert status.exit_code == 1


def test_status_critical_checks_cover_install_health() -> None:
    assert {
        "tamper_integrity",
        "launcher_not_noop",
        "custom_rules",
        "runtime_source",
        "hook_python_missing",
    } <= STATUS_CRITICAL_CHECKS


def test_protect_trailing_slash_and_relative_aliases(fake_home: Path) -> None:
    vault = fake_home / "My Vault"
    vault.mkdir()
    home = fake_home

    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern=str(vault) + "/",
        name="Vault",
        action="block",
        repo=False,
    )
    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern=str(vault),
        name="Vault",
        action="block",
        repo=False,
    )
    rules = load_mutable_rules(global_rules_path(home), source="global")
    vault_rule = next(r for r in rules if r.name == "Vault")
    assert len(vault_rule.paths) == 1
    assert vault_rule.paths[0] == canonicalize_protect_path(str(vault), home=home)
    assert not vault_rule.paths[0].endswith("/")

    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern="./secrets",
        name="Secrets",
        action="block",
        repo=False,
    )
    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern="secrets",
        name="Secrets",
        action="block",
        repo=False,
    )
    rules = load_mutable_rules(global_rules_path(home), source="global")
    secrets = next(r for r in rules if r.name == "Secrets")
    assert len(secrets.paths) == 1
    assert secrets.paths[0] == str((home / "secrets").resolve())

    messages = remove_protect_rule(
        home=home,
        workspace=None,
        selector=str(vault),
        repo=False,
    )
    assert messages
    rules = load_mutable_rules(global_rules_path(home), source="global")
    assert not any(r.name == "Vault" for r in rules)


def test_protect_path_alias_key_trailing_slash(fake_home: Path) -> None:
    base = str(fake_home / "Vault")
    assert protect_path_alias_key(base, home=fake_home) == protect_path_alias_key(
        base + "/", home=fake_home
    )


def test_cli_protect_unprotect_trailing_slash(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = fake_home / "Client Files"
    vault.mkdir()
    monkeypatch.chdir(fake_home)
    env = {**os.environ, "HOME": str(fake_home)}

    first = runner.invoke(app, ["protect", str(vault) + "/"], env=env)
    assert first.exit_code == 0, first.output
    second = runner.invoke(app, ["protect", str(vault)], env=env)
    assert second.exit_code == 0, second.output

    rules = load_mutable_rules(global_rules_path(fake_home), source="global")
    assert len(rules) == 1
    assert len(rules[0].paths) == 1

    removed = runner.invoke(app, ["unprotect", str(vault), "--global"], env=env)
    assert removed.exit_code == 0, removed.output
    rules = load_mutable_rules(global_rules_path(fake_home), source="global")
    assert rules == []


def test_activity_invalid_since_errors() -> None:
    with pytest.raises(ActivitySinceError):
        parse_since("not-a-date")
    assert parse_since(None) is None
    assert parse_since("") is None
    assert parse_since("2026-01-01T00:00:00+00:00") is not None


def test_activity_cli_invalid_since_exits(fake_home: Path) -> None:
    log = fake_home / ".scope" / "logs" / "activity.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        '{"ts":"2024-01-01T00:00:00+00:00","type":"test","severity":"harmless"}\n',
        encoding="utf-8",
    )
    result = runner.invoke(app, ["activity", "--since", "not-a-date", "--json"])
    assert result.exit_code == 1
    assert "Invalid --since" in (result.stderr or result.stdout)

    ok = runner.invoke(
        app,
        ["activity", "--since", "2025-01-01T00:00:00+00:00", "--json"],
    )
    assert ok.exit_code == 0
    assert json.loads(ok.stdout)["events"] == []


def test_activity_query_rejects_invalid_since(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    log.write_text("{}\n", encoding="utf-8")
    with pytest.raises(ActivitySinceError):
        query_activity(log, since="yesterday")
