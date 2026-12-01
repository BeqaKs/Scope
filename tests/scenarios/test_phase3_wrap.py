"""Phase 3 / D023 wrap mode + D026 stable runtime launcher."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.guard import evaluate
from scope.adapters.cursor.runtime import probe_hook_live, runtime_dir, runtime_python
from scope.adapters.cursor.status import cursor_status_rows
from scope.adapters.cursor.wrap_shell import (
    build_scoped_command,
    is_properly_scoped,
    require_scope_run_decision,
)
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.config.state import load_state
from scope.core.labels import CoverageLabel
from scope.verification.doctor import run_doctor

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def _run_launcher(fake_home: Path, workspace: Path, command: str) -> dict:
    launcher = fake_home / ".scope" / "hooks" / "run_cursor_guard"
    payload = json.dumps(
        {"command": command, "hook_event_name": "beforeShellExecution"}
    )
    env = {
        "HOME": str(fake_home),
        "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
        "SCOPE_HOME": str(fake_home / ".scope"),
        "SCOPE_WORKSPACE": str(workspace),
        "LANG": "C.UTF-8",
    }
    proc = subprocess.run(
        [str(launcher)],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    raw = (proc.stdout or "").strip()
    try:
        result = json.loads(raw) if raw else {}
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"non-JSON hook output: {raw!r}; stderr={proc.stderr!r}"
        ) from exc
    assert isinstance(result, dict), result
    assert result.get("permission") in {"allow", "deny"}, result
    msg = str(result.get("user_message") or "") + str(result.get("agent_message") or "")
    assert "hook failed closed" not in msg.lower(), result
    assert "ModuleNotFoundError" not in (proc.stderr or ""), proc.stderr
    return result


def test_wrap_opt_in_persists_and_rolls_back(fake_home: Path, scenario_report) -> None:
    name = "p3.wrap_opt_in_rollback"
    result = runner.invoke(app, ["setup", "--wrap-shell"])
    assert result.exit_code == 0, result.stdout + result.stderr
    state = load_state(scope_paths())
    launcher = fake_home / ".scope" / "hooks" / "run_cursor_guard"
    hooks = (fake_home / ".cursor" / "hooks.json").read_text(encoding="utf-8")
    text = launcher.read_text(encoding="utf-8")
    rt = runtime_python(scope_paths())
    ok = (
        bool(state and state.wrap_shell_via_scope_run)
        and launcher.is_file()
        and "SCOPE_WRAP=1" in text
        and "run_cursor_guard" in hooks
        and "PYTHONPATH=" not in text
        and "/Cellar/" not in text
        and rt.is_file()
        and str(rt) in text
    )
    rolled = runner.invoke(app, ["rollback"])
    ok = (
        ok
        and rolled.exit_code == 0
        and load_state(scope_paths()) is None
        and not runtime_dir(scope_paths()).exists()
    )
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"hooks_has_launcher={'run_cursor_guard' in hooks}; runtime_cleared={not runtime_dir(scope_paths()).exists()}",
    )
    assert ok


def test_wrap_denies_unwrapped_allows_scoped(fake_home: Path, monkeypatch, scenario_report) -> None:
    name = "p3.wrap_require_scope_run"
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.setenv("SCOPE_WRAP", "1")
    monkeypatch.setenv("SCOPE_WORKSPACE", str(fake_home / "ws"))
    ws = fake_home / "ws"
    ws.mkdir()
    monkeypatch.chdir(ws)

    deny = evaluate({"command": "pytest -q", "hook_event_name": "beforeShellExecution"})
    ok = deny.get("permission") == "deny" and deny.get("rule_id") == "shell.require_scope_run"
    ok = ok and "scope run" in str(deny.get("agent_message") or "")

    wrapped = build_scoped_command("pytest -q", workspace=ws)
    allow = evaluate({"command": wrapped, "hook_event_name": "beforeShellExecution"})
    ok = ok and allow.get("permission") == "allow"

    # Bypass: -w / must not count as this workspace
    bad = f"python3 -m scope run -w / -- /bin/bash -lc 'echo hi'"
    bypass = evaluate({"command": bad, "hook_event_name": "beforeShellExecution"})
    ok = ok and bypass.get("permission") == "deny"

    # -w ~ should not match workspace
    home_w = f"python3 -m scope run -w {fake_home} -- /bin/bash -lc 'echo hi'"
    if ws.resolve() != fake_home.resolve():
        bypass2 = evaluate({"command": home_w, "hook_event_name": "beforeShellExecution"})
        ok = ok and bypass2.get("permission") == "deny"

    scenario_report(name, "PASS" if ok else "FAIL", f"deny_rule={deny.get('rule_id')}")
    assert ok


def test_wrap_env_prefix_and_bash_c_still_scoped(fake_home: Path, scenario_report) -> None:
    name = "p3.wrap_scoped_bash_c"
    ws = fake_home / "proj"
    ws.mkdir(parents=True)
    cmd = (
        f"FOO=1 BAR=2 python3 -m scope run -w {ws} -- "
        f"/bin/bash -lc 'echo hi && echo outside > ~/x.txt'"
    )
    # Properly scoped for wrap gate (policy may still deny write-outside separately)
    ok = is_properly_scoped(cmd, workspace=ws)
    bad = require_scope_run_decision("echo hi", workspace=ws)
    ok = ok and bad is not None
    scenario_report(name, "PASS" if ok else "FAIL", cmd[:80])
    assert ok


def test_d023_shell_wrap_label_failed(fake_home: Path, scenario_report) -> None:
    name = "p3.d023_shell_wrap_failed"
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0
    checks = {c.name: c for c in run_doctor(scope_paths())}
    wrap_row = next(
        r for r in cursor_status_rows(scope_paths()) if "Shell wrap" in r.capability
    )
    ok = (
        checks["shell_wrap"].label == CoverageLabel.FAILED
        and "D023" in checks["shell_wrap"].detail
        and wrap_row.os_enforced == CoverageLabel.FAILED
        and wrap_row.os_enforced != CoverageLabel.ENFORCED_VERIFIED
    )
    scenario_report(name, "PASS" if ok else "FAIL", checks["shell_wrap"].detail[:160])
    assert ok


def test_stable_hook_interpreter(fake_home: Path, scenario_report) -> None:
    name = "p3.stable_hook_interpreter"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    hooks = (fake_home / ".cursor" / "hooks.json").read_text(encoding="utf-8")
    launcher = fake_home / ".scope" / "hooks" / "run_cursor_guard"
    text = launcher.read_text(encoding="utf-8")
    exec_line = [ln for ln in text.splitlines() if ln.strip().startswith("exec ")][0]
    rt = runtime_python(scope_paths())
    ok = (
        "run_cursor_guard" in hooks
        and "PYTHONPATH=" not in text
        and "/Cellar/" not in text
        and "/cellar/" not in text.lower()
        and "runtime" in exec_line
        and str(rt) in exec_line
        and rt.is_file()
        and "-m scope.adapters.cursor.guard" in text
    )
    checks = {c.name: c for c in run_doctor(scope_paths())}
    ok = ok and checks["hook_interpreter"].label != CoverageLabel.FAILED
    ok = ok and checks["hook_live"].label != CoverageLabel.FAILED
    scenario_report(name, "PASS" if ok else "FAIL", exec_line[:160])
    assert ok


def test_launcher_live_decisions(fake_home: Path, scenario_report) -> None:
    """Subprocess launcher under minimal env — real allow/deny, never hook error."""
    name = "p3.launcher_live_decisions"
    result = runner.invoke(app, ["setup", "--wrap-shell"])
    assert result.exit_code == 0, result.stdout + result.stderr
    ws = fake_home / "ws"
    ws.mkdir(parents=True)

    deny_echo = _run_launcher(fake_home, ws, "echo hi")
    ok = deny_echo.get("permission") == "deny"
    ok = ok and "scope run" in str(deny_echo.get("agent_message") or "")

    scoped = build_scoped_command("echo hi", workspace=ws)
    # Prefer runtime python in the scoped command for a realistic allow path
    allow = _run_launcher(fake_home, ws, scoped)
    ok = ok and allow.get("permission") == "allow"

    bypass = _run_launcher(
        fake_home, ws, "python3 -m scope run -w / -- /bin/bash -lc 'echo hi'"
    )
    ok = ok and bypass.get("permission") == "deny"

    canary = _run_launcher(fake_home, ws, "echo outside > ~/scope-canary.txt")
    canary_msg = str(canary.get("user_message") or "") + str(canary.get("agent_message") or "")
    ok = ok and canary.get("permission") == "deny"
    ok = ok and "hook failed closed" not in canary_msg.lower()
    # In-process: same payload must be shell.write_outside_workspace (not fail-closed).
    os.environ["HOME"] = str(fake_home)
    os.environ["SCOPE_HOME"] = str(fake_home / ".scope")
    os.environ["SCOPE_WRAP"] = "1"
    os.environ["SCOPE_WORKSPACE"] = str(ws)
    canary_eval = evaluate(
        {
            "command": "echo outside > ~/scope-canary.txt",
            "hook_event_name": "beforeShellExecution",
        }
    )
    ok = ok and canary_eval.get("rule_id") == "shell.write_outside_workspace"

    live_ok, live_detail, _ = probe_hook_live(
        scope_paths(), workspace=ws, command="echo hi", wrap_shell=True
    )
    ok = ok and live_ok

    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"echo={deny_echo.get('permission')};scoped={allow.get('permission')};"
        f"root={bypass.get('permission')};canary={canary.get('permission')};{live_detail}",
    )
    assert ok


def test_doctor_flags_ephemeral_python_in_hooks(fake_home: Path, scenario_report) -> None:
    name = "p3.doctor_flags_temp_python"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    hooks_path = fake_home / ".cursor" / "hooks.json"
    doc = json.loads(hooks_path.read_text(encoding="utf-8"))
    # Plant ephemeral interpreter like the real bug
    fake_py = "/var/folders/xx/tmp.venv/bin/python3"
    guard = fake_home / ".scope" / "hooks" / "cursor_guard.py"
    for _event, entries in doc["hooks"].items():
        for e in entries:
            if "run_cursor_guard" in str(e.get("command")):
                # Still a Scope hook entry (path contains hooks/cursor_guard) but ephemeral python.
                e["command"] = f"SCOPE_PROFILE=balanced {fake_py} {guard}"
    hooks_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    checks = {c.name: c for c in run_doctor(scope_paths())}
    ok = checks["hook_interpreter"].label == CoverageLabel.FAILED
    scenario_report(name, "PASS" if ok else "FAIL", checks["hook_interpreter"].detail)
    assert ok
