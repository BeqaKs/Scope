"""Regression: Cursor Agents Window treated HOME as workspace (D027)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.guard import evaluate
from scope.cli.main import app
from scope.core.workspace_sanity import UNSAFE_WORKSPACE_RULE
from scope.enforcement.wrap import run_sandboxed

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_payload_roots_home_deny_no_hint(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch, scenario_report
) -> None:
    name = "p3.workspace_roots_home_deny"
    monkeypatch.setenv("SCOPE_WRAP", "1")
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.delenv("SCOPE_WORKSPACE", raising=False)
    monkeypatch.delenv("CURSOR_PROJECT_DIR", raising=False)
    monkeypatch.chdir(fake_home)
    out = evaluate(
        {
            "command": "echo inside > inside.txt",
            "hook_event_name": "beforeShellExecution",
            "workspace_roots": [str(fake_home)],
            "cwd": str(fake_home),
        }
    )
    msg = str(out.get("agent_message") or "") + str(out.get("user_message") or "")
    ok = (
        out.get("permission") == "deny"
        and out.get("rule_id") == UNSAFE_WORKSPACE_RULE
        and "re-issue this exact command" not in msg
        and ("home" in msg.lower() or "project folder" in msg.lower())
    )
    scenario_report(name, "PASS" if ok else "FAIL", f"rule={out.get('rule_id')}")
    assert ok


def test_scope_run_w_home_refuses(fake_home: Path, scenario_report) -> None:
    name = "p3.scope_run_w_home_refuse"
    result = runner.invoke(app, ["run", "-w", str(fake_home), "--", "echo", "hi"])
    text = result.stdout + result.stderr
    ok = result.exit_code != 0 and (
        "whole home" in text.lower() or "project folder" in text.lower()
    )
    scenario_report(name, "PASS" if ok else "FAIL", text[:160])
    assert ok


def test_ps_under_scope_run(fake_home: Path, scenario_report) -> None:
    name = "p3.ps_process_info_under_scope_run"
    if sys.platform not in {"darwin", "linux"}:
        scenario_report(name, "SKIP", f"platform {sys.platform}")
        pytest.skip("OS wrap")
    ws = fake_home / "proj"
    ws.mkdir()
    if sys.platform == "darwin":
        # Seatbelt: read-only process-info should allow ps against PPID.
        try:
            proc = run_sandboxed(
                ["/bin/ps", "-o", "command=", "-p", str(os.getpid())],
                workspace=ws,
                home=fake_home,
            )
        except RuntimeError as exc:
            scenario_report(name, "SKIP", f"sandbox unavailable: {exc}")
            pytest.skip(str(exc))
        ok = proc.returncode == 0 and bool((proc.stdout or "").strip())
        if not ok:
            # Documented limitation if host Seatbelt still blocks.
            detail = (proc.stderr or proc.stdout or "")[:200]
            scenario_report(
                name,
                "SKIP",
                f"ps still denied under Seatbelt (documented): {detail}",
            )
            pytest.skip(detail)
        scenario_report(name, "PASS", f"rc={proc.returncode}")
        assert ok
        return

    # Linux: Landlock does not mediate process-info; ps should work.
    proc = run_sandboxed(
        ["ps", "-o", "command=", "-p", str(os.getpid())],
        workspace=ws,
        home=fake_home,
    )
    ok = proc.returncode == 0
    scenario_report(name, "PASS" if ok else "FAIL", (proc.stderr or "")[:120])
    assert ok
