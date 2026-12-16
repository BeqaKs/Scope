"""D053: hook runner shim — missing python, timeout, crash, bad payload (fake HOME)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters import hook_runner
from scope.adapters.cursor.runtime import RuntimeInstallError, safe_hook_command
from scope.cli.main import app
from scope.config.paths import scope_paths

runner = CliRunner()


def _setup(fake_home: Path) -> Path:
    (fake_home / ".cursor").mkdir(exist_ok=True)
    assert runner.invoke(app, ["setup"]).exit_code == 0
    return scope_paths().hooks_dir / "run_cursor_guard"


def test_launcher_allows_when_python_missing(fake_home: Path, tmp_path: Path) -> None:
    from scope.hardening.alerts import (
        PYTHON_MISSING_RULE,
        python_missing_alert_active,
        python_missing_flag_path,
    )

    launcher = _setup(fake_home)
    paths = scope_paths()
    text = launcher.read_text(encoding="utf-8")
    missing = tmp_path / "no-such-python"
    lines = []
    for line in text.splitlines(keepends=True):
        if line.startswith("SCOPE_PY="):
            lines.append(f"SCOPE_PY={missing}\n")
        else:
            lines.append(line)
    launcher.write_text("".join(lines), encoding="utf-8")
    launcher.chmod(0o700)

    ws = tmp_path / "ws"
    ws.mkdir()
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
        env={
            "HOME": str(fake_home),
            "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8",
        },
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    assert "allowing this turn" in (proc.stderr or "").lower() or "python missing" in (
        proc.stderr or ""
    ).lower()
    payload = json.loads(proc.stdout.strip())
    assert payload.get("permission") == "allow"

    # Loud alert: flag + high-severity activity event for ScopeBar / watch.
    assert python_missing_alert_active(paths)
    assert python_missing_flag_path(paths).is_file()
    log = paths.logs_dir / "activity.jsonl"
    assert log.is_file()
    lines_out = [json.loads(ln) for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    hits = [e for e in lines_out if e.get("rule_id") == PYTHON_MISSING_RULE]
    assert hits
    assert hits[-1].get("severity") == "high"
    assert hits[-1].get("permission") == "allow"


def test_hook_runner_allows_when_scope_home_missing(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOPE_HOME", str(fake_home / "missing-scope"))
    monkeypatch.setenv("SCOPE_ADAPTER", "cursor")
    monkeypatch.setenv("HOME", str(fake_home))
    assert hook_runner.main([]) == 0


def test_hook_runner_blocks_on_timeout(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (fake_home / ".scope").mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("SCOPE_HOME", str(fake_home / ".scope"))
    monkeypatch.setenv("SCOPE_ADAPTER", "cursor")
    monkeypatch.setenv("SCOPE_HOOK_TIMEOUT", "1")

    def _slow(_module: str) -> int:
        import time

        # Longer than SCOPE_HOOK_TIMEOUT=1 so the alarm fires; keep short for CI.
        time.sleep(2)
        return 0

    monkeypatch.setattr(hook_runner, "_run_guard", _slow)
    assert hook_runner.main([]) == 2


def test_hook_runner_blocks_on_crash(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (fake_home / ".scope").mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("SCOPE_HOME", str(fake_home / ".scope"))
    monkeypatch.setenv("SCOPE_ADAPTER", "cursor")

    def _boom(_module: str) -> int:
        raise RuntimeError("boom")

    monkeypatch.setattr(hook_runner, "_run_guard", _boom)
    assert hook_runner.main([]) == 2


def test_guard_blocks_malformed_payload(fake_home: Path, tmp_path: Path) -> None:
    launcher = _setup(fake_home)
    proc = subprocess.run(
        [str(launcher)],
        input="not-json",
        capture_output=True,
        text=True,
        env={
            "HOME": str(fake_home),
            "PATH": "/usr/bin:/bin:" + str(Path(sys.executable).parent),
            "SCOPE_HOME": str(scope_paths().scope_home),
            "SCOPE_PROBE": "1",
            "LANG": "C.UTF-8",
        },
        timeout=30,
    )
    assert proc.returncode == 2
    payload = json.loads((proc.stdout or "").strip())
    assert payload.get("permission") == "deny"


def test_launcher_uses_hook_runner_not_raw_guard(fake_home: Path) -> None:
    launcher = _setup(fake_home)
    text = launcher.read_text(encoding="utf-8")
    assert "scope.adapters.hook_runner" in text
    assert "SCOPE_PY=" in text


def test_safe_hook_command_ok_and_rejects_metacharacters(tmp_path: Path) -> None:
    good = tmp_path / "run_cursor_guard"
    good.write_text("#!/bin/sh\n", encoding="utf-8")
    assert safe_hook_command(good) == str(good)

    class Nasty(type(good)):
        def __str__(self) -> str:  # type: ignore[override]
            return "/tmp/evil; rm -rf /"

        def expanduser(self) -> Path:
            return self

    with pytest.raises(RuntimeInstallError):
        safe_hook_command(Nasty(good))
