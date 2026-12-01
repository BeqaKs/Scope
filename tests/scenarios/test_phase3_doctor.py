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
    ok = result.exit_code == 0 and "hooks_integrity" in result.stdout
    # Without verify, last_verify must not claim enforced-verified... wait, doctor may
    # show configured-unverified for last_verify — never enforced without probes.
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
    # Incomplete plant must not make hardlink/os rows falsely enforced via doctor shell_wrap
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


def test_status_wrap_row_honesty(fake_home: Path, scenario_report) -> None:
    name = "p3.status_wrap_honesty"
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0
    rows = cursor_status_rows(scope_paths())
    wrap = next(r for r in rows if r.capability.startswith("Shell wrap"))
    ok = wrap.os_enforced == CoverageLabel.CONFIGURED_UNVERIFIED
    if __import__("sys").platform in {"linux", "darwin"}:
        save_probe_results(scope_paths(), verify_os_boundaries())
        wrap2 = next(
            r for r in cursor_status_rows(scope_paths()) if r.capability.startswith("Shell wrap")
        )
        ok = ok and wrap2.os_enforced == CoverageLabel.ENFORCED_VERIFIED
    scenario_report(name, "PASS" if ok else "FAIL", wrap.detail)
    assert ok
