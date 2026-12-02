"""Doctor/init live probes must not pollute activity.jsonl (D045)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.activity.probe import is_probe_event
from scope.activity.query import query_activity
from scope.activity.recorder import ActivityRecorder
from scope.activity.summary import summarize_events
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.models import EvidenceKind

runner = CliRunner()


def test_recorder_skips_when_scope_probe_env(
    fake_home: Path, monkeypatch
) -> None:
    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    monkeypatch.setenv("SCOPE_PROBE", "1")
    ActivityRecorder(log).emit(
        "policy_decision",
        evidence=EvidenceKind.INFERRED,
        permission="deny",
        rule_id="workspace.unsafe",
    )
    assert not log.is_file() or log.read_text(encoding="utf-8").strip() == ""


def test_query_and_summary_ignore_probe_tagged_lines(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    lines = [
        {
            "ts": "2026-12-02T00:00:00Z",
            "type": "policy_decision",
            "severity": "harmless",
            "permission": "allow",
            "adapter": "cursor",
        },
        {
            "ts": "2026-12-02T00:00:01Z",
            "type": "policy_decision",
            "severity": "medium",
            "permission": "deny",
            "rule_id": "workspace.unsafe",
            "probe": True,
            "adapter": "cursor",
        },
    ]
    log.write_text(
        "".join(json.dumps(x) + "\n" for x in lines),
        encoding="utf-8",
    )
    assert is_probe_event(lines[1])
    result = query_activity(log)
    assert len(result.events) == 1
    assert result.events[0].get("permission") == "allow"
    summary = summarize_events(lines)
    assert summary.total == 1
    assert summary.by_severity["medium"] == 0
    assert summary.by_severity["harmless"] == 1


def test_doctor_leaves_activity_jsonl_unchanged(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    setup = runner.invoke(app, ["setup", "--adapter", "cursor"])
    assert setup.exit_code == 0, setup.stdout + (setup.stderr or "")

    paths = scope_paths()
    log = paths.logs_dir / "activity.jsonl"
    # Snapshot after setup (may include lifecycle events). Doctor must not append.
    before = log.read_text(encoding="utf-8") if log.is_file() else ""
    before_stat = log.stat() if log.is_file() else None

    # Doctor from HOME cwd historically triggered workspace.unsafe denials.
    result = runner.invoke(app, ["doctor", "--workspace", str(fake_home)])
    # Doctor may exit 1 on failed checks; activity must still be untouched.
    assert result.exit_code in {0, 1}, result.stdout + (result.stderr or "")
    after = log.read_text(encoding="utf-8") if log.is_file() else ""
    assert after == before
    if before_stat is not None and log.is_file():
        assert log.stat().st_size == before_stat.st_size
    # Probe must still have run (hook_live reported in doctor text).
    assert ("hook_live" in result.stdout) or ("Live hook probe" in result.stdout)
