"""Status honesty: enforced-verified only when session probes passed."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.status import cursor_status_rows
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.labels import CoverageLabel
from scope.enforcement.probes import save_probe_results
from scope.enforcement.wrap import ProbeOutcome, verify_os_boundaries

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_no_enforced_verified_without_probes(fake_home: Path, scenario_report) -> None:
    name = "status.no_enforced_without_probes"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    rows = cursor_status_rows(scope_paths())
    offenders = [
        (r.capability, r.os_enforced.value)
        for r in rows
        if r.os_enforced == CoverageLabel.ENFORCED_VERIFIED
        or r.agent == CoverageLabel.ENFORCED_VERIFIED
        or r.hook == CoverageLabel.ENFORCED_VERIFIED
    ]
    ok = not offenders
    scenario_report(name, "PASS" if ok else "FAIL", f"offenders={offenders}")
    assert ok


def test_enforced_verified_requires_probe_cache(fake_home: Path, scenario_report) -> None:
    name = "status.enforced_after_verify"
    if sys.platform not in {"linux", "darwin"}:
        scenario_report(name, "SKIP", f"unsupported {sys.platform}")
        pytest.skip("OS wrap required")
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    before = cursor_status_rows(paths)
    assert all(r.os_enforced != CoverageLabel.ENFORCED_VERIFIED for r in before)

    outcomes = verify_os_boundaries()
    save_probe_results(paths, outcomes)
    after = cursor_status_rows(paths)
    fs_row = next(r for r in after if r.capability.startswith("OS FS boundary"))
    ok = fs_row.os_enforced == CoverageLabel.ENFORCED_VERIFIED
    # Network: linux must stay unsupported; darwin enforced only if probes passed
    net_row = next(r for r in after if r.capability.startswith("Network deny"))
    if sys.platform == "linux":
        ok = ok and net_row.os_enforced == CoverageLabel.UNSUPPORTED
    else:
        ok = ok and net_row.os_enforced == CoverageLabel.ENFORCED_VERIFIED
    hl_row = next(r for r in after if r.capability.startswith("Hardlink create deny"))
    ok = ok and hl_row.os_enforced == CoverageLabel.ENFORCED_VERIFIED
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"fs={fs_row.os_enforced.value};net={net_row.os_enforced.value};hl={hl_row.os_enforced.value}",
    )
    assert ok


def test_fails_if_label_claims_enforcement_without_probe(fake_home: Path, scenario_report) -> None:
    """Regression: planting a fake enforced label path without matching probes must not happen."""
    name = "status.probe_gate"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    # Save incomplete probe set — missing deny_symlink_ssh_read etc.
    save_probe_results(
        paths,
        [
            ProbeOutcome("allow_workspace_write", True, "planted", "test"),
            ProbeOutcome("deny_ssh_read", True, "planted", "test"),
        ],
    )
    rows = cursor_status_rows(paths)
    fs_row = next(r for r in rows if r.capability.startswith("OS FS boundary"))
    ok = fs_row.os_enforced != CoverageLabel.ENFORCED_VERIFIED
    scenario_report(name, "PASS" if ok else "FAIL", fs_row.detail)
    assert ok
