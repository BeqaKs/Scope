"""Phase 3 opt-in shell wrap (D017)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.guard import evaluate
from scope.adapters.cursor.wrap_shell import build_scoped_command, probe_wrap_rewriter
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.config.state import load_state

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_wrap_opt_in_persists_and_rolls_back(fake_home: Path, scenario_report) -> None:
    name = "p3.wrap_opt_in_rollback"
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0
    state = load_state(scope_paths())
    hooks = (fake_home / ".cursor" / "hooks.json").read_text(encoding="utf-8")
    ok = bool(state and state.wrap_shell_via_scope_run) and "SCOPE_WRAP=1" in hooks
    rolled = runner.invoke(app, ["rollback"])
    ok = ok and rolled.exit_code == 0
    # After rollback, Scope state cleared; Cursor hooks restored (no Scope wrap marker required)
    ok = ok and load_state(scope_paths()) is None
    scenario_report(name, "PASS" if ok else "FAIL", f"wrap_in_hooks={'SCOPE_WRAP=1' in hooks}")
    assert ok


def test_wrap_updated_command_on_allow(fake_home: Path, monkeypatch, scenario_report) -> None:
    name = "p3.wrap_updated_command"
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.setenv("SCOPE_WRAP", "1")
    monkeypatch.chdir(fake_home)
    out = evaluate({"command": "pytest -q", "hook_event_name": "beforeShellExecution"})
    ok = out.get("permission") == "allow" and "updatedCommand" in out
    ok = ok and "-m scope run" in str(out.get("updatedCommand"))
    # Deny path must not wrap
    deny = evaluate({"command": "rm -rf /", "hook_event_name": "beforeShellExecution"})
    ok = ok and deny.get("permission") == "deny" and "updatedCommand" not in deny
    scenario_report(name, "PASS" if ok else "FAIL", str(out.get("updatedCommand", ""))[:120])
    assert ok


def test_wrap_rewriter_probe(scenario_report) -> None:
    name = "p3.wrap_rewriter_probe"
    ok, detail = probe_wrap_rewriter(workspace=Path.cwd())
    built = build_scoped_command("true", workspace=Path.cwd())
    ok = ok and "-m scope run" in built
    scenario_report(name, "PASS" if ok else "FAIL", detail)
    assert ok
