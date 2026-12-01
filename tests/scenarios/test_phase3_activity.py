"""Phase 3 activity history scenarios."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.activity.recorder import ActivityRecorder
from scope.cli.main import app
from scope.core.models import EvidenceKind

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_activity_lists_decisions_with_rule_reason(fake_home: Path, scenario_report) -> None:
    name = "p3.activity_rule_reason"
    log = fake_home / ".scope" / "logs" / "activity.jsonl"
    rec = ActivityRecorder(log)
    rec.emit(
        "policy_decision",
        evidence=EvidenceKind.INFERRED,
        profile="balanced",
        permission="deny",
        rule_id="fs.protected",
        reason="protected path: /.ssh/id_rsa",
        command="cat ~/.ssh/id_rsa",
    )
    rec.emit(
        "policy_decision",
        evidence=EvidenceKind.INFERRED,
        profile="balanced",
        permission="allow",
        rule_id="default.allow",
        reason="permitted",
        command="pytest -q",
    )
    result = runner.invoke(app, ["activity", "--json"])
    ok = result.exit_code == 0
    data = json.loads(result.stdout)
    events = data.get("events") or []
    deny = [e for e in events if e.get("permission") == "deny"]
    ok = ok and deny and deny[0].get("rule_id") == "fs.protected"
    ok = ok and "FAKE_PRIVATE" not in result.stdout
    scenario_report(name, "PASS" if ok else "FAIL", f"events={len(events)}")
    assert ok


def test_activity_blocked_filter_and_corrupt_lines(fake_home: Path, scenario_report) -> None:
    name = "p3.activity_corrupt_and_blocked"
    log = fake_home / ".scope" / "logs"
    log.mkdir(parents=True, exist_ok=True)
    path = log / "activity.jsonl"
    path.write_text(
        "{not-json\n"
        + json.dumps(
            {
                "ts": "2026-12-01T00:00:00+00:00",
                "type": "policy_decision",
                "evidence": "inferred",
                "permission": "deny",
                "rule_id": "shell.destructive",
                "profile": "strict",
            }
        )
        + "\n"
        + json.dumps(
            {
                "ts": "2026-12-01T00:01:00+00:00",
                "type": "policy_decision",
                "evidence": "inferred",
                "permission": "allow",
                "rule_id": "default.allow",
                "profile": "strict",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    blocked = runner.invoke(app, ["activity", "--blocked", "--json"])
    data = json.loads(blocked.stdout)
    ok = (
        blocked.exit_code == 0
        and data.get("lines_bad") == 1
        and len(data.get("events") or []) == 1
        and data["events"][0]["permission"] == "deny"
    )
    scenario_report(name, "PASS" if ok else "FAIL", str(data)[:160])
    assert ok


def test_activity_redacts_secrets(fake_home: Path, scenario_report) -> None:
    name = "p3.activity_no_secrets"
    log = fake_home / ".scope" / "logs" / "activity.jsonl"
    ActivityRecorder(log).emit(
        "policy_decision",
        evidence=EvidenceKind.OBSERVED,
        command="export AWS_SECRET_ACCESS_KEY=supersecret GITHUB_TOKEN=ghp_x",
        permission="deny",
        rule_id="shell.sensitive_path",
        reason="FAKE_PRIVATE_KEY_MATERIAL",
    )
    result = runner.invoke(app, ["log", "--json"])
    text = result.stdout
    ok = (
        result.exit_code == 0
        and "supersecret" not in text
        and "ghp_x" not in text
        and "FAKE_PRIVATE_KEY_MATERIAL" not in text
        and "[REDACTED]" in text
    )
    scenario_report(name, "PASS" if ok else "FAIL", text[:160].replace("\n", " "))
    assert ok
