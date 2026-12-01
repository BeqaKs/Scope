"""Phase 3 named verify scenarios + report."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


@pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="OS wrap")
def test_verify_list_and_named_scenario(fake_home: Path, scenario_report) -> None:
    name = "p3.verify_named_scenarios"
    listed = runner.invoke(app, ["verify", "--list"])
    ok = listed.exit_code == 0 and "fs_core" in listed.stdout and "hardlink" in listed.stdout
    fs = runner.invoke(app, ["verify", "--scenario", "fs_core"])
    ok = ok and fs.exit_code == 0 and "scenario:fs_core:PASS" in fs.stdout
    hl = runner.invoke(app, ["verify", "--scenario", "hardlink"])
    ok = ok and hl.exit_code == 0 and "scenario:hardlink:PASS" in hl.stdout
    paths = scope_paths()
    ok = ok and (paths.scope_home / "last_verify.json").is_file()
    ok = ok and (paths.scope_home / "last_scenarios.json").is_file()
    scenario_report(name, "PASS" if ok else "FAIL", fs.stdout.splitlines()[0] if fs.stdout else "")
    assert ok


@pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="OS wrap")
def test_verify_user_scenario_override(fake_home: Path, scenario_report) -> None:
    name = "p3.verify_user_yaml"
    paths = scope_paths()
    paths.ensure()
    user = paths.scenarios_dir / "tiny.yaml"
    user.write_text(
        "name: tiny\ndescription: user scenario\ninclude_network: false\n"
        "require_probes:\n  - allow_workspace_write\n  - deny_ssh_read\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["verify", "--scenario", "tiny"])
    ok = result.exit_code == 0 and "scenario:tiny:PASS" in result.stdout
    scenario_report(name, "PASS" if ok else "FAIL", result.stdout[:120])
    assert ok


@pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="OS wrap")
def test_report_markdown_json_no_secrets(fake_home: Path, scenario_report) -> None:
    name = "p3.report_no_secrets"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    assert runner.invoke(app, ["verify", "--scenario", "fs_core"]).exit_code == 0
    # Plant a redacted activity line
    from scope.activity.recorder import ActivityRecorder
    from scope.core.models import EvidenceKind

    ActivityRecorder(scope_paths().logs_dir / "activity.jsonl").emit(
        "policy_decision",
        evidence=EvidenceKind.INFERRED,
        permission="deny",
        rule_id="fs.protected",
        reason="FAKE_PRIVATE_KEY_MATERIAL",
        command="AWS_SECRET_ACCESS_KEY=sekrit cat id_rsa",
    )
    result = runner.invoke(app, ["report"])
    ok = result.exit_code == 0
    paths = scope_paths()
    md = (paths.reports_dir / "latest.md").read_text(encoding="utf-8")
    js = json.loads((paths.reports_dir / "latest.json").read_text(encoding="utf-8"))
    ok = ok and "FAKE_PRIVATE_KEY_MATERIAL" not in md and "sekrit" not in md
    ok = ok and "FAKE_PRIVATE_KEY_MATERIAL" not in json.dumps(js)
    ok = ok and "Activity summary" in md
    scenario_report(name, "PASS" if ok else "FAIL", str(paths.reports_dir))
    assert ok
