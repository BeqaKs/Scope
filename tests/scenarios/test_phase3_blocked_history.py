"""Regression: OS sandbox denials and hook denials appear under activity --blocked."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.guard import evaluate
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.verification.report import build_report_payload

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


@pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="OS wrap required")
def test_run_and_hook_denials_in_blocked_and_report(
    fake_home: Path, scenario_report, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "p3.blocked_os_and_hook_in_history"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    home = fake_home
    ws = home / "ws"
    ws.mkdir()
    ssh = home / ".ssh"
    ssh.mkdir()
    key = ssh / "id_rsa"
    key.write_text("FAKE_PRIVATE_KEY_MATERIAL\n", encoding="utf-8")

    # 1) OS sandbox denial via scope run
    run = runner.invoke(
        app,
        ["run", "-w", str(ws), "--", "/bin/cat", str(key)],
    )
    assert run.exit_code != 0

    # 2) Hook / policy denial (same sensitive command)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.delenv("SCOPE_WRAP", raising=False)
    hook_out = evaluate(
        {"command": "cat ~/.ssh/id_rsa", "hook_event_name": "beforeShellExecution"}
    )
    assert hook_out.get("permission") == "deny"

    blocked = runner.invoke(app, ["activity", "--blocked", "--json"])
    data = json.loads(blocked.stdout)
    events = data.get("events") or []
    kinds = {(e.get("type"), e.get("rule_id"), e.get("permission")) for e in events}
    has_os = any(
        e.get("type") == "os_run"
        and e.get("permission") == "deny"
        and e.get("rule_id") == "os.sandbox_deny"
        for e in events
    )
    has_hook = any(
        e.get("type") == "policy_decision"
        and e.get("permission") == "deny"
        and e.get("rule_id")
        for e in events
    )
    blob = json.dumps(events)
    no_secret = "FAKE_PRIVATE_KEY_MATERIAL" not in blob

    report = build_report_payload(paths)
    top = report.get("activity_summary", {}).get("top_rules") or []
    top_ids = {t.get("rule_id") for t in top}
    ok = (
        blocked.exit_code == 0
        and has_os
        and has_hook
        and no_secret
        and "os.sandbox_deny" in top_ids
        and any(str(r).startswith("shell.") or str(r).startswith("fs.") for r in top_ids)
    )
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"os={has_os};hook={has_hook};top={top_ids};kinds={kinds}",
    )
    assert ok
