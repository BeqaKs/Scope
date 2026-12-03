"""Phase 3 doctor scenarios — honest labels."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.status import cursor_status_rows
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.labels import CoverageLabel
from scope.enforcement.probes import save_probe_results
from scope.enforcement.wrap import ProbeOutcome, verify_os_boundaries
from scope.verification.doctor import run_doctor

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_doctor_after_setup(fake_home: Path, scenario_report) -> None:
    name = "p3.doctor_after_setup"
    assert runner.invoke(app, ["setup"]).exit_code == 0
    result = runner.invoke(app, ["doctor"])
    # Human doctor uses friendly labels; raw ids live under --json / --verbose.
    ok = result.exit_code == 0 and "Cursor hooks present" in result.stdout
    payload = runner.invoke(app, ["doctor", "--json"])
    ok = ok and payload.exit_code == 0 and "cursor_hooks_integrity" in payload.stdout
    checks = run_doctor(scope_paths())
    enforced = [c for c in checks if c.label == CoverageLabel.ENFORCED_VERIFIED]
    ok = ok and not enforced
    scenario_report(name, "PASS" if ok else "FAIL", f"enforced={[(c.name, c.label.value) for c in enforced]}")
    assert ok


def test_doctor_enforced_only_with_probes(fake_home: Path, scenario_report) -> None:
    name = "p3.doctor_probe_gated"
    if __import__("sys").platform not in {"linux", "darwin"}:
        scenario_report(name, "SKIP", "OS wrap required")
        pytest.skip("OS wrap")
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    outcomes = verify_os_boundaries()
    save_probe_results(paths, outcomes)
    checks = {c.name: c for c in run_doctor(paths)}
    ok = checks["last_verify"].label == CoverageLabel.ENFORCED_VERIFIED
    save_probe_results(
        paths,
        [ProbeOutcome("allow_workspace_write", True, "planted", "test")],
    )
    checks2 = {c.name: c for c in run_doctor(paths)}
    ok = ok and checks2["last_verify"].label != CoverageLabel.ENFORCED_VERIFIED
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"fresh={checks['last_verify'].label.value};stale={checks2['last_verify'].label.value}",
    )
    assert ok


def test_shell_wrap_never_enforced_from_rewriter_alone(fake_home: Path, scenario_report) -> None:
    name = "p3.shell_wrap_not_enforced_from_rewriter"
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0
    paths = scope_paths()
    save_probe_results(
        paths,
        [
            ProbeOutcome("wrap_shell_rewriter_active", True, "rewriter ok", "test"),
            ProbeOutcome("allow_workspace_write", True, "planted", "test"),
            ProbeOutcome("deny_ssh_read", True, "planted", "test"),
            ProbeOutcome("deny_outside_write", True, "planted", "test"),
            ProbeOutcome("deny_symlink_ssh_read", True, "planted", "test"),
            ProbeOutcome("deny_cursor_hooks_write", True, "planted", "test"),
            ProbeOutcome("deny_scope_state_write", True, "planted", "test"),
        ],
    )
    checks = {c.name: c for c in run_doctor(paths)}
    wrap_row = next(r for r in cursor_status_rows(paths) if "Shell wrap" in r.capability)
    ok = (
        checks["shell_wrap"].label == CoverageLabel.FAILED
        and wrap_row.os_enforced == CoverageLabel.FAILED
        and "D023" in checks["shell_wrap"].detail
    )
    scenario_report(name, "PASS" if ok else "FAIL", checks["shell_wrap"].detail[:160])
    assert ok
