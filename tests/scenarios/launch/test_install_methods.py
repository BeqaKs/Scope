"""Install-method axis: brew opt / cli_venv / source runtime (fake HOME)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.runtime import (
    MODE_CLI_VENV,
    MODE_SOURCE,
    homebrew_opt_python,
    is_cellar_or_ephemeral,
    read_runtime_stamp,
    write_guard_launcher,
)
from scope.cli.main import app
from scope.config.paths import scope_paths

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_install_source_runtime_stamp(fake_home: Path, scenario_report) -> None:
    name = "install.source"
    (fake_home / ".cursor").mkdir()
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(app, ["setup", "--project", str(ws)]).exit_code == 0
    stamp = read_runtime_stamp(scope_paths())
    ok = stamp is not None and str(stamp.get("mode") or MODE_SOURCE) in {
        MODE_SOURCE,
        MODE_CLI_VENV,
    }
    # Dev checkouts usually build source_runtime; installed CI may be cli_venv.
    scenario_report(name, "PASS" if ok else "FAIL", f"stamp={stamp}")
    assert ok


def test_install_brew_opt_not_cellar_in_launcher(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario_report
) -> None:
    name = "install.brew_opt"
    prefix = tmp_path / "hb"
    formula = "scope-guard"
    version = "1.0.0rc3"
    cellar = prefix / "Cellar" / formula / version / "libexec" / "bin" / "python"
    opt = prefix / "opt" / formula / "libexec" / "bin" / "python"
    cellar.parent.mkdir(parents=True)
    opt.parent.mkdir(parents=True)
    cellar.write_text("#!/bin/sh\n", encoding="utf-8")
    cellar.chmod(0o755)
    opt.symlink_to(cellar)
    monkeypatch.setenv("HOMEBREW_PREFIX", str(prefix))
    rewritten = homebrew_opt_python(cellar)
    ok = rewritten == opt and not is_cellar_or_ephemeral(rewritten)
    scenario_report(name, "PASS" if ok else "FAIL", f"rewritten={rewritten}")
    assert ok


def test_install_cli_venv_launcher_avoids_cellar(
    fake_home: Path, scenario_report
) -> None:
    name = "install.cli_venv_or_source_launcher"
    (fake_home / ".cursor").mkdir()
    paths = scope_paths()
    paths.ensure()
    launcher = write_guard_launcher(
        paths, profile_name="balanced", wrap_shell=False, rebuild_runtime=False
    )
    text = launcher.read_text(encoding="utf-8")
    ok = "/Cellar/" not in text and "hook_runner" in text and "SCOPE_PY=" in text
    stamp = read_runtime_stamp(paths)
    scenario_report(name, "PASS" if ok else "FAIL", f"mode={stamp}")
    assert ok


def test_doctor_json_after_setup(fake_home: Path, scenario_report) -> None:
    name = "install.doctor_json"
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    result = runner.invoke(app, ["doctor", "--json"])
    payload = json.loads(result.output)
    names = {c["name"] for c in payload["checks"]}
    ok = "hook_interpreter" in names and "tamper_integrity" in names
    scenario_report(name, "PASS" if ok else "FAIL", f"ok={payload.get('ok')}")
    assert ok
