"""Install / init packaging surfaces — fake HOME only."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.base import AdapterId
from scope.cli.init_flow import DetectedAgent, choose_adapters, detect_agents
from scope.cli.main import app
from scope.config.paths import scope_paths

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[1]

_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(rc\d+)?$")
_BREW_TAG_RE = re.compile(r"brew-v\d+\.\d+\.\d+(rc\d+)?")


def test_pyproject_dist_name_and_rc_version() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["name"] == "getscope"
    version = str(data["project"]["version"])
    assert _VERSION_RE.fullmatch(version), version
    assert data["project"]["requires-python"] == ">=3.11"
    scripts = data["project"]["scripts"]
    assert scripts["scope"] == "scope.cli.main:app"
    wheel = data["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert "src/scope" in wheel["packages"]
    assert "poc" not in str(wheel.get("packages"))


def test_formula_and_install_scripts_exist() -> None:
    assert not (ROOT / "Formula" / "scope.rb").exists()
    formula = (ROOT / "Formula" / "scope-guard.rb").read_text(encoding="utf-8")
    assert "class ScopeGuard < Formula" in formula
    assert "beqaks/tap/scope-guard" in formula
    assert "REPLACE_WITH_RELEASE_TARBALL_SHA256" in formula
    assert "virtualenv_create" in formula
    assert _BREW_TAG_RE.search(formula), "stub formula should cite a brew-v* tag example"
    install = (ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
    assert "pipx" in install and "uv tool" in install
    assert "beqaks/tap" in install
    assert "scope-guard" in install
    assert "scope-bar" in install
    assert "brew install --cask" in install
    assert "sudo " not in install and "\nsudo" not in install

    updater = (ROOT / "scripts" / "homebrew_update_formula.sh").read_text(encoding="utf-8")
    assert "scope-guard.rb" in updater
    assert "homebrew-tap" in updater
    assert "sha256" in updater


def test_release_workflow_trusted_publishing() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "pypa/gh-action-pypi-publish" in workflow
    assert "id-token: write" in workflow
    assert "test.pypi.org" in workflow
    assert "https://pypi.org/project/getscope/" in workflow
    assert "https://test.pypi.org/project/getscope/" in workflow
    assert "contains(github.ref_name, 'rc')" in workflow
    assert "PYPI_API_TOKEN" not in workflow
    assert "password:" not in workflow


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
    u = runner.invoke(app, ["uninstall", "--adapter", "all", "-y"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    assert "uninstall complete" in u.stdout


def test_setup_interactive_yes_aliases_init(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    r = runner.invoke(app, ["setup", "--interactive", "-y"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "Detected agents" in r.stdout
