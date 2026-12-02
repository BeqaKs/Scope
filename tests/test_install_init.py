"""Install / init packaging surfaces — fake HOME only."""

from __future__ import annotations

import tomllib
from pathlib import Path

from typer.testing import CliRunner

from scope.cli.main import app
from scope.cli.init_flow import DetectedAgent, choose_adapters, detect_agents
from scope.adapters.base import AdapterId
from scope.config.paths import scope_paths

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_dist_name_is_scope_guard() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["name"] == "scope-guard"
    assert data["project"]["requires-python"] == ">=3.11"
    scripts = data["project"]["scripts"]
    assert scripts["scope"] == "scope.cli.main:app"
    wheel = data["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert "src/scope" in wheel["packages"]
    assert "poc" not in str(wheel.get("packages"))


def test_formula_and_install_scripts_exist() -> None:
    formula = (ROOT / "Formula" / "scope.rb").read_text(encoding="utf-8")
    assert "class Scope < Formula" in formula
    assert "REPLACE_WITH_RELEASE_TARBALL_SHA256" in formula
    assert "virtualenv_create" in formula
    install = (ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
    assert "pipx" in install and "uv tool" in install
    assert "brew install" in install
    assert "sudo " not in install and "\nsudo" not in install
    updater = (ROOT / "scripts" / "homebrew_update_formula.sh").read_text(encoding="utf-8")
    assert "sha256" in updater


def test_choose_adapters_yes_uses_detected() -> None:
    detected = [
        DetectedAgent(AdapterId.CURSOR, True, "c"),
        DetectedAgent(AdapterId.CLAUDE_CODE, False, "cl"),
        DetectedAgent(AdapterId.CODEX, True, "x"),
    ]
    assert choose_adapters(detected, assume_yes=True) == [
        AdapterId.CURSOR,
        AdapterId.CODEX,
    ]


def test_choose_adapters_yes_empty_installs_all() -> None:
    detected = [
        DetectedAgent(AdapterId.CURSOR, False, "c"),
        DetectedAgent(AdapterId.CLAUDE_CODE, False, "cl"),
        DetectedAgent(AdapterId.CODEX, False, "x"),
    ]
    assert choose_adapters(detected, assume_yes=True) == [
        AdapterId.CURSOR,
        AdapterId.CLAUDE_CODE,
        AdapterId.CODEX,
    ]


def test_init_yes_and_uninstall_all(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    (fake_home / ".claude").mkdir()
    (fake_home / ".codex").mkdir()
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )

    r = runner.invoke(app, ["init", "-y"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "Detected agents" in r.stdout
    assert (fake_home / ".cursor" / "hooks.json").is_file() or (
        fake_home / ".scope" / "hooks"
    ).is_dir()
    paths = scope_paths()
    assert detect_agents(paths)

    # Uninstall restores backups for all adapters.
    u = runner.invoke(app, ["uninstall", "--adapter", "all"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    assert "uninstall complete" in u.stdout


def test_setup_interactive_yes_aliases_init(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    r = runner.invoke(app, ["setup", "--interactive", "-y"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "Detected agents" in r.stdout
