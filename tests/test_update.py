"""``scope update`` — fake HOME + mocked brew/gh; never touch real ~/.scope."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.install_stamp import write_stamp
from scope.config.paths import scope_paths
from scope.update import brew as brew_mod
from scope.update.brew import BrewError, ensure_github_api_token
from scope.update.detect import InstallOrigin, resolve_origin
from scope.update.flow import run_update

runner = CliRunner()

SECRET_TOKEN = "ghs_test_secret_token_do_not_leak"


def _env(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    monkeypatch.delenv("HOMEBREW_GITHUB_API_TOKEN", raising=False)
    os.environ["HOME"] = str(fake_home)
    return fake_home


def _origin(
    method: str,
    *,
    version: str = "1.0.0rc4",
    hint: str | None = None,
) -> InstallOrigin:
    return InstallOrigin(
        method=method,  # type: ignore[arg-type]
        stamp_method="brew" if method == "brew" else None,
        cli_path="/opt/homebrew/bin/scope",
        installed_version=version,
        hint=hint,
    )


class _BrewScript:
    """Scripted ``subprocess.run`` for brew/gh/pgrep."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.formula_version = "1.0.0rc4"
        self.formula_outdated = False
        self.formula_available = "1.0.0rc4"
        self.cask_installed = False
        self.cask_version = "1.0.0rc4"
        self.cask_outdated = False
        self.cask_available = "1.0.0rc4"
        self.upgrade_fail = False
        self.gh_token: str | None = SECRET_TOKEN
        self.gh_fail = False

    def __call__(self, cmd: list[str] | tuple[str, ...], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        argv = [str(x) for x in cmd]
        self.calls.append(argv)
        # Never let a real brew/gh run.
        bin0 = Path(argv[0]).name if argv else ""
        if bin0 == "gh" or argv[:2] == ["gh", "auth"] or (len(argv) >= 2 and argv[1] == "auth"):
            if self.gh_fail or not self.gh_token:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="not logged in")
            return subprocess.CompletedProcess(argv, 0, stdout=self.gh_token + "\n", stderr="")
        if bin0 == "pgrep":
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")

        # brew …
        args = argv[1:]
        if args[:1] == ["update"]:
            return subprocess.CompletedProcess(argv, 0, stdout="Updated.\n", stderr="")
        if args[:2] == ["list", "--versions"] and "scope-guard" in args:
            return subprocess.CompletedProcess(
                argv, 0, stdout=f"scope-guard {self.formula_version}\n", stderr=""
            )
        if args[:2] == ["outdated", "--quiet"] and "scope-guard" in args:
            out = "scope-guard\n" if self.formula_outdated else ""
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
        if args[:1] == ["info"] and "scope-guard" in args:
            payload = {
                "formulae": [
                    {
                        "name": "scope-guard",
                        "versions": {"stable": self.formula_available},
                    }
                ],
                "casks": [],
            }
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(payload), stderr="")
        if args[:2] == ["list", "--cask"] and args[-1] == "scope-bar" and "--versions" not in args:
            code = 0 if self.cask_installed else 1
            return subprocess.CompletedProcess(argv, code, stdout="scope-bar\n" if code == 0 else "", stderr="")
        if args[:3] == ["list", "--cask", "--versions"]:
            if not self.cask_installed:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")
            return subprocess.CompletedProcess(
                argv, 0, stdout=f"scope-bar {self.cask_version}\n", stderr=""
            )
        if args[:3] == ["outdated", "--cask", "--quiet"]:
            out = "scope-bar\n" if self.cask_outdated else ""
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
        if args[:1] == ["info"] and "--cask" in args:
            payload = {
                "formulae": [],
                "casks": [{"token": "scope-bar", "version": self.cask_available}],
            }
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(payload), stderr="")
        if args[:2] == ["upgrade", "scope-guard"]:
            if self.upgrade_fail:
                return subprocess.CompletedProcess(
                    argv, 1, stdout="", stderr=f"Error: boom token={SECRET_TOKEN}"
                )
            self.formula_outdated = False
            self.formula_version = self.formula_available
            return subprocess.CompletedProcess(argv, 0, stdout="Upgraded.\n", stderr="")
        if args[:3] == ["upgrade", "--cask", "scope-bar"]:
            self.cask_outdated = False
            self.cask_version = self.cask_available
            return subprocess.CompletedProcess(argv, 0, stdout="Upgraded cask.\n", stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")


def test_help_lists_update() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "update" in result.stdout


def test_ensure_token_from_gh(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _BrewScript()
    env, err = ensure_github_api_token(
        {"PATH": "/usr/bin"},
        which=lambda name: "/usr/bin/gh" if name == "gh" else None,
        run=script,
    )
    assert err is None
    assert env["HOMEBREW_GITHUB_API_TOKEN"] == SECRET_TOKEN
    # Token must not appear in the error channel we would show users
    assert err is None


def test_ensure_token_missing_gh_and_env() -> None:
    env, err = ensure_github_api_token(
        {"PATH": "/usr/bin"},
        which=lambda _name: None,
        run=_BrewScript(),
    )
    assert "HOMEBREW_GITHUB_API_TOKEN" not in env or not env.get("HOMEBREW_GITHUB_API_TOKEN")
    assert err is not None
    assert "HOMEBREW_GITHUB_API_TOKEN" in err
    assert "gh auth" in err
    assert SECRET_TOKEN not in err


def test_check_brew_outdated(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="brew", cli="/opt/homebrew/bin/scope", version="1.0.0rc4")
    script = _BrewScript()
    script.formula_outdated = True
    script.formula_available = "1.0.1"
    monkeypatch.setenv("HOMEBREW_GITHUB_API_TOKEN", "already-set")

    result = run_update(
        paths,
        check_only=True,
        assume_yes=True,
        which=lambda n: f"/usr/local/bin/{n}" if n in {"brew", "gh"} else None,
        run=script,
        env=dict(os.environ),
    )
    assert result.ok
    assert result.check_only
    assert "1.0.0rc4" in result.message
    assert "1.0.1" in result.message
    assert SECRET_TOKEN not in result.message
    # --check must not upgrade
    assert not any("upgrade" in " ".join(c) for c in script.calls)


def test_brew_already_latest(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="brew", cli="/opt/homebrew/bin/scope")
    script = _BrewScript()
    monkeypatch.setenv("HOMEBREW_GITHUB_API_TOKEN", "already-set")

    result = run_update(
        paths,
        check_only=False,
        assume_yes=True,
        which=lambda n: f"/usr/local/bin/{n}" if n in {"brew", "gh"} else None,
        run=script,
        env=dict(os.environ),
    )
    assert result.ok
    assert result.brew_report is not None
    assert result.brew_report.already_latest
    assert "up to date" in result.message.lower()
    assert any(c[1:] == ["update"] or c[-1] == "update" for c in script.calls)
    assert not any("upgrade" in c for c in script.calls if "scope-guard" in c)


def test_brew_upgrade_and_skip_absent_cask(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="brew", cli="/opt/homebrew/bin/scope")
    script = _BrewScript()
    script.formula_outdated = True
    script.formula_available = "1.0.1"
    script.cask_installed = False
    monkeypatch.setenv("HOMEBREW_GITHUB_API_TOKEN", "already-set")

    result = run_update(
        paths,
        assume_yes=True,
        which=lambda n: f"/usr/local/bin/{n}" if n in {"brew", "gh"} else None,
        run=script,
        env=dict(os.environ),
    )
    assert result.ok
    assert result.brew_report is not None
    assert result.brew_report.updated_formula
    assert not result.brew_report.updated_cask
    assert any("scope-bar cask not installed" in n for n in result.brew_report.notes)
    assert not any("--cask" in c and "upgrade" in c for c in script.calls)


def test_brew_failure_readable(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="brew", cli="/opt/homebrew/bin/scope")
    script = _BrewScript()
    script.formula_outdated = True
    script.formula_available = "1.0.1"
    script.upgrade_fail = True
    monkeypatch.setenv("HOMEBREW_GITHUB_API_TOKEN", SECRET_TOKEN)

    result = run_update(
        paths,
        assume_yes=True,
        which=lambda n: f"/usr/local/bin/{n}" if n in {"brew", "gh"} else None,
        run=script,
        env=dict(os.environ),
    )
    assert not result.ok
    assert "brew upgrade scope-guard" in result.message
    assert SECRET_TOKEN not in result.message
    assert SECRET_TOKEN not in (result.failed_command or [])


def test_pipx_prints_hint(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(
        paths,
        method="pipx",
        cli=str(fake_home / ".local/pipx/venvs/getscope/bin/scope"),
    )

    result = run_update(paths, assume_yes=True, confirm=lambda _p: True)
    assert result.ok
    assert result.origin.method == "pipx"
    assert result.origin.hint == "pipx upgrade getscope"
    assert "brew upgrade" not in (result.origin.hint or "")
    assert "git+https://" not in (result.origin.hint or "")


def test_uv_prints_hint(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(
        paths,
        method="uv",
        cli=str(fake_home / ".local/share/uv/tools/getscope/bin/scope"),
    )
    monkeypatch.setattr(
        "scope.update.detect._editable_checkout_root",
        lambda: None,
    )

    result = run_update(paths, assume_yes=True, confirm=lambda _p: True)
    assert result.ok
    assert result.origin.method == "uv"
    assert result.origin.hint == "uv tool upgrade getscope"
    assert "git+https://" not in (result.origin.hint or "")


def test_pip_venv_prints_hint(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="venv", cli=str(fake_home / "project/.venv/bin/scope"))
    monkeypatch.setattr(
        "scope.update.detect._editable_checkout_root",
        lambda: None,
    )

    result = run_update(paths, assume_yes=True)
    assert result.ok
    assert result.origin.method == "pip"
    assert result.origin.hint == "pip install -U getscope"
    assert "git+https://" not in (result.origin.hint or "")


def test_editable_prints_git_pull(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="venv", cli=str(fake_home / "Scope/.venv/bin/scope"))
    checkout = fake_home / "Scope"
    checkout.mkdir()
    monkeypatch.setattr(
        "scope.update.flow.resolve_origin",
        lambda paths, **kw: InstallOrigin(
            method="editable",
            stamp_method="venv",
            cli_path=str(checkout / ".venv/bin/scope"),
            installed_version="1.0.0rc4",
            checkout_root=checkout,
            hint='git pull && pip install -e ".[dev]"',
        ),
    )
    result = run_update(paths, assume_yes=True)
    assert result.ok
    assert result.origin.method == "editable"
    assert "git pull" in (result.origin.hint or "")


def test_check_cli_flag(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="pipx", cli=str(fake_home / ".local/pipx/venvs/getscope/bin/scope"))

    result = runner.invoke(app, ["update", "--check"])
    assert result.exit_code == 0, result.stdout + result.stderr
    assert "pipx" in result.stdout.lower() or "Install" in result.stdout
    assert SECRET_TOKEN not in result.stdout
    assert SECRET_TOKEN not in result.stderr


def test_confirm_cancel(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="pipx", cli=str(fake_home / ".local/pipx/venvs/getscope/bin/scope"))

    result = run_update(paths, assume_yes=False, confirm=lambda _p: False)
    assert result.ok
    assert result.message == "Cancelled."


def test_brew_error_redacts_token() -> None:
    with pytest.raises(BrewError) as excinfo:
        brew_mod._run_brew(
            ["brew", "upgrade", "scope-guard"],
            env={"HOMEBREW_GITHUB_API_TOKEN": SECRET_TOKEN},
            run=lambda *a, **k: subprocess.CompletedProcess(
                ["brew", "upgrade", "scope-guard"],
                1,
                stdout="",
                stderr=f"download failed Authorization: Bearer {SECRET_TOKEN}",
            ),
            label="brew upgrade scope-guard",
        )
    assert SECRET_TOKEN not in str(excinfo.value)
    assert "<redacted>" in str(excinfo.value)


def test_rules_toml_untouched(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="pipx", cli=str(fake_home / ".local/pipx/venvs/getscope/bin/scope"))
    rules = paths.scope_home / "rules.toml"
    rules.write_text('protect = ["~/secret"]\n', encoding="utf-8")
    rules.chmod(0o444)
    before = rules.read_bytes()

    result = run_update(paths, assume_yes=True)
    assert result.ok
    assert rules.read_bytes() == before
    assert (rules.stat().st_mode & 0o777) == 0o444


def test_resolve_origin_brew_from_stamp(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="brew", cli="/opt/homebrew/bin/scope")
    monkeypatch.setattr("scope.update.detect._editable_checkout_root", lambda: None)
    origin = resolve_origin(paths, installed_version="1.0.0rc4")
    assert origin.method == "brew"
    assert origin.hint is None


def test_resolve_origin_unknown_points_at_pypi(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _env(fake_home, monkeypatch)
    paths = scope_paths()
    paths.ensure()
    write_stamp(paths, method="unknown", cli=str(fake_home / "bin/scope"))
    monkeypatch.setattr("scope.update.detect._editable_checkout_root", lambda: None)
    origin = resolve_origin(paths, installed_version="1.0.0")
    assert origin.method == "unknown"
    assert origin.hint == "pip install -U getscope"
