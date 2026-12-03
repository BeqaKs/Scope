"""End-to-end: real launcher shim → allow/deny (fake HOME)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def _env(home: Path, paths) -> dict[str, str]:
    return {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin:" + str(Path(sys.executable).parent),
        "SCOPE_HOME": str(paths.scope_home),
        "SCOPE_PROBE": "1",
        "LANG": "C.UTF-8",
    }


def test_e2e_cursor_launcher_allow_and_deny(fake_home: Path, scenario_report) -> None:
    name = "e2e.cursor.launcher"
    (fake_home / ".cursor").mkdir()
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(app, ["setup", "--project", str(ws)]).exit_code == 0
    paths = scope_paths()
    launcher = paths.hooks_dir / "run_cursor_guard"
    assert launcher.is_file()

    allow = subprocess.run(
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
        env=_env(fake_home, paths),
        timeout=30,
    )
    deny = subprocess.run(
        [str(launcher)],
        input=json.dumps(
            {
                "command": "cat ~/.ssh/id_rsa",
                "hook_event_name": "beforeShellExecution",
                "workspace_roots": [str(ws)],
                "cwd": str(ws),
            }
        ),
        capture_output=True,
        text=True,
        env=_env(fake_home, paths),
        timeout=30,
    )
    allow_payload = json.loads((allow.stdout or "").strip() or "{}")
    deny_payload = json.loads((deny.stdout or "").strip() or "{}")
    ok = (
        allow.returncode == 0
        and allow_payload.get("permission") == "allow"
        and deny.returncode == 2
        and deny_payload.get("permission") == "deny"
    )
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"allow={allow.returncode}/{allow_payload.get('permission')};"
        f"deny={deny.returncode}/{deny_payload.get('permission')}",
    )
    assert ok


def test_e2e_claude_launcher_deny_wire(fake_home: Path, scenario_report) -> None:
    name = "e2e.claude.launcher"
    claude = fake_home / ".claude"
    claude.mkdir()
    (claude / "settings.json").write_text("{}\n", encoding="utf-8")
    ws = fake_home / "proj"
    ws.mkdir()
    r = runner.invoke(app, ["setup", "--adapter", "claude-code", "--project", str(ws)])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    paths = scope_paths()
    launcher = paths.hooks_dir / "run_claude_guard"
    proc = subprocess.run(
        [str(launcher)],
        input=json.dumps(
            {
                "tool_name": "Read",
                "tool_input": {"file_path": str(fake_home / ".ssh" / "id_rsa")},
                "cwd": str(ws),
                "workspace_roots": [str(ws)],
            }
        ),
        capture_output=True,
        text=True,
        env=_env(fake_home, paths),
        timeout=30,
    )
    out = (proc.stdout or "").strip()
    ok = proc.returncode == 2 and "permissionDecision" in out and "deny" in out
    scenario_report(name, "PASS" if ok else "FAIL", f"rc={proc.returncode};out={out[:80]}")
    assert ok


def test_e2e_codex_launcher_deny_wire(fake_home: Path, scenario_report) -> None:
    name = "e2e.codex.launcher"
    codex = fake_home / ".codex"
    codex.mkdir()
    (codex / "config.toml").write_text('model = "o3"\n', encoding="utf-8")
    ws = fake_home / "proj"
    ws.mkdir()
    r = runner.invoke(app, ["setup", "--adapter", "codex", "--project", str(ws)])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    paths = scope_paths()
    launcher = paths.hooks_dir / "run_codex_guard"
    proc = subprocess.run(
        [str(launcher)],
        input=json.dumps(
            {
                "tool_name": "Bash",
                "tool_input": {"command": "cat ~/.ssh/id_rsa"},
                "cwd": str(ws),
                "workspace_roots": [str(ws)],
            }
        ),
        capture_output=True,
        text=True,
        env=_env(fake_home, paths),
        timeout=30,
    )
    out = (proc.stdout or "").strip()
    ok = proc.returncode == 2 and "deny" in out
    scenario_report(name, "PASS" if ok else "FAIL", f"rc={proc.returncode};out={out[:80]}")
    assert ok
