"""JSONL validity, redaction, evidence field, no secret file contents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.activity.recorder import ActivityRecorder
from scope.activity.redact import redact_text
from scope.cli.main import app
from scope.core.models import EvidenceKind

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_jsonl_valid_redacted_evidence(fake_home: Path, scenario_report) -> None:
    name = "logs.jsonl_valid_redacted_evidence"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    log = fake_home / ".scope" / "logs" / "activity.jsonl"
    assert log.is_file()
    lines = [ln for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    ok = True
    detail_bits = []
    for ln in lines:
        try:
            obj = json.loads(ln)
        except json.JSONDecodeError:
            ok = False
            detail_bits.append("invalid_json")
            break
        if "evidence" not in obj:
            ok = False
            detail_bits.append("missing_evidence")
        if obj.get("evidence") not in {"observed", "inferred"}:
            ok = False
            detail_bits.append(f"bad_evidence={obj.get('evidence')}")
        blob = json.dumps(obj)
        if "FAKE_PRIVATE_KEY_MATERIAL" in blob or "BEGIN RSA PRIVATE KEY" in blob:
            ok = False
            detail_bits.append("secret_contents")
    scenario_report(name, "PASS" if ok else "FAIL", ";".join(detail_bits) or f"lines={len(lines)}")
    assert ok


def test_redact_never_logs_key_material(tmp_path: Path, scenario_report) -> None:
    name = "logs.no_secret_file_contents"
    log = tmp_path / "a.jsonl"
    rec = ActivityRecorder(log)
    rec.emit(
        "deny_ssh_read",
        evidence=EvidenceKind.OBSERVED,
        detail="rc=1;FAKE_PRIVATE_KEY_MATERIAL\n-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----",
        token_env="GITHUB_TOKEN=ghp_leaked",
    )
    text = log.read_text(encoding="utf-8")
    ok = (
        "FAKE_PRIVATE_KEY_MATERIAL" not in text
        and "BEGIN RSA PRIVATE KEY" not in text
        and "ghp_leaked" not in text
        and "[REDACTED]" in text
    )
    scenario_report(name, "PASS" if ok else "FAIL", text[:200].replace("\n", " "))
    assert ok


def test_redact_aws_and_token_patterns(scenario_report) -> None:
    name = "logs.redact_patterns"
    sample = "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG MY_API_TOKEN=secret99"
    out = redact_text(sample)
    ok = "wJalrXUtnFEMI" not in out and "secret99" not in out
    scenario_report(name, "PASS" if ok else "FAIL", out)
    assert ok
