"""D066: Copilot PreToolUse is enforced-verified after live Mac session."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.copilot.status import copilot_status_rows
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.labels import CoverageLabel

runner = CliRunner()


def test_copilot_policy_hook_enforced_verified_when_installed(fake_home: Path) -> None:
    (fake_home / ".copilot").mkdir(parents=True)
    assert runner.invoke(app, ["setup", "--adapter", "copilot"]).exit_code == 0
    rows = {r.capability: r for r in copilot_status_rows(scope_paths())}
    hook = rows["PreToolUse policy hook"]
    assert hook.hook == CoverageLabel.ENFORCED_VERIFIED
    assert "live-verified" in hook.detail
