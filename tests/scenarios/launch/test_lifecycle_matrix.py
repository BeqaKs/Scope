"""Lifecycle × agent matrix under fake HOME (D055)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.hardening.alerts import python_missing_alert_active
from scope.hardening.integrity import check_integrity

pytestmark = [pytest.mark.scenario]
runner = CliRunner()

AGENTS = (
    ("cursor", []),
    ("claude-code", ["--adapter", "claude-code"]),
    ("codex", ["--adapter", "codex"]),
)


def _seed(home: Path, agent: str) -> Path:
    ws = home / "proj"
    ws.mkdir(exist_ok=True)
    if agent == "cursor":
        (home / ".cursor").mkdir(exist_ok=True)
    elif agent == "claude-code":
        d = home / ".claude"
        d.mkdir(exist_ok=True)
        (d / "settings.json").write_text("{}\n", encoding="utf-8")
    else:
        d = home / ".codex"
        d.mkdir(exist_ok=True)
        (d / "config.toml").write_text('model = "o3"\n', encoding="utf-8")
    return ws


@pytest.mark.parametrize("agent,extra", AGENTS, ids=[a[0] for a in AGENTS])
def test_fresh_install(fake_home: Path, agent: str, extra: list[str], scenario_report) -> None:
    name = f"life.{agent}.fresh"
    ws = _seed(fake_home, agent)
    r = runner.invoke(app, ["setup", *extra, "--project", str(ws)])
    paths = scope_paths()
    ok = r.exit_code == 0 and paths.state_file.is_file()
    if agent == "cursor":
        ok = ok and (paths.hooks_dir / "run_cursor_guard").is_file()
    elif agent == "claude-code":
        ok = ok and (paths.hooks_dir / "run_claude_guard").is_file()
    else:
        ok = ok and (paths.hooks_dir / "run_codex_guard").is_file()
    scenario_report(name, "PASS" if ok else "FAIL", f"code={r.exit_code}")
    assert ok, r.stdout + (r.stderr or "")


@pytest.mark.parametrize("agent,extra", AGENTS, ids=[a[0] for a in AGENTS])
def test_upgrade_idempotent(fake_home: Path, agent: str, extra: list[str], scenario_report) -> None:
    name = f"life.{agent}.upgrade"
    ws = _seed(fake_home, agent)
    r1 = runner.invoke(app, ["setup", *extra, "--project", str(ws)])
    r2 = runner.invoke(app, ["setup", *extra, "--project", str(ws)])
    ok = r1.exit_code == 0 and r2.exit_code == 0 and check_integrity(scope_paths()).ok
    scenario_report(name, "PASS" if ok else "FAIL", f"e1={r1.exit_code};e2={r2.exit_code}")
    assert ok


@pytest.mark.parametrize("agent,extra", AGENTS, ids=[a[0] for a in AGENTS])
def test_reinstall_via_repair(fake_home: Path, agent: str, extra: list[str], scenario_report) -> None:
    name = f"life.{agent}.reinstall"
    ws = _seed(fake_home, agent)
    assert runner.invoke(app, ["setup", *extra, "--project", str(ws)]).exit_code == 0
    paths = scope_paths()
    launcher = next(paths.hooks_dir.glob("run_*_guard"))
    launcher.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    r = runner.invoke(app, ["repair"])
    ok = r.exit_code == 0 and check_integrity(paths).ok and "hook_runner" in launcher.read_text()
    scenario_report(name, "PASS" if ok else "FAIL", f"code={r.exit_code}")
    assert ok


def test_uninstall_while_hooks_registered_allows(fake_home: Path, scenario_report) -> None:
    """D051/D053: after uninstall, registered Cursor launcher must still allow."""
    name = "life.cursor.uninstall_while_registered"
    _seed(fake_home, "cursor")
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    launcher = paths.hooks_dir / "run_cursor_guard"
    hooks = {
        "version": 1,
        "hooks": {"beforeShellExecution": [{"command": str(launcher), "failClosed": True}]},
    }
    from tests.conftest import unlock_managed

    unlock_managed(fake_home / ".cursor" / "hooks.json").write_text(
        json.dumps(hooks), encoding="utf-8"
    )
    assert runner.invoke(app, ["uninstall", "-y"]).exit_code == 0
    assert launcher.is_file()
    proc = subprocess.run([str(launcher)], capture_output=True, text=True, timeout=5)
    ok = proc.returncode == 0 and "allow" in (proc.stdout or "")
    scenario_report(name, "PASS" if ok else "FAIL", f"rc={proc.returncode}")
    assert ok


def test_interpreter_missing_raises_alert(fake_home: Path, tmp_path: Path, scenario_report) -> None:
    name = "life.cursor.python_missing"
    _seed(fake_home, "cursor")
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    launcher = paths.hooks_dir / "run_cursor_guard"
    missing = tmp_path / "gone-python"
    text = launcher.read_text(encoding="utf-8")
    lines = [
        f"SCOPE_PY={missing}\n" if line.startswith("SCOPE_PY=") else line
        for line in text.splitlines(keepends=True)
    ]
    launcher.write_text("".join(lines), encoding="utf-8")
    launcher.chmod(0o700)
    ws = fake_home / "proj"
    proc = subprocess.run(
        [str(launcher)],
        input=json.dumps(
            {
                "command": "echo hi",
                "hook_event_name": "beforeShellExecution",
                "workspace_roots": [str(ws)],
                "cwd": str(ws),
            }
        ),
        capture_output=True,
        text=True,
        env={"HOME": str(fake_home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        timeout=10,
    )
    ok = (
        proc.returncode == 0
        and python_missing_alert_active(paths)
        and json.loads(proc.stdout.strip()).get("permission") == "allow"
    )
    scenario_report(name, "PASS" if ok else "FAIL", f"rc={proc.returncode}")
    assert ok
