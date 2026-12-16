"""install.json stamp + ScopeBar discovery / init-uninstall contracts — fake HOME."""

from __future__ import annotations

import json
import os
from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.base import AdapterId, ApplyResult
from scope.bar.client import (
    APP_NAME,
    QUIT_ARG,
    REGISTER_LOGIN_ARG,
    UNREGISTER_LOGIN_ARG,
    BarActionResult,
    brew_uninstall_hints,
    default_system_bar_locations,
    discover_app,
    launch_app,
    parse_bar_search_paths_env,
    unregister_login_item,
)
from scope.cli.init_flow import _one_next_step
from scope.cli.main import app
from scope.config.install_stamp import load_stamp, write_stamp
from scope.config.paths import scope_paths
from scope.config.profiles import ProfileName

runner = CliRunner()


def test_write_and_load_install_stamp(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    stamp = write_stamp(
        paths,
        app=fake_home / "Applications" / "ScopeBar.app",
        method="brew",
        cli="/opt/homebrew/bin/scope",
        version="1.0.0rc4",
    )
    assert stamp.method == "brew"
    assert stamp.cli.endswith("scope")
    assert stamp.app.endswith("ScopeBar.app")
    loaded = load_stamp(paths)
    assert loaded is not None
    assert loaded.version == "1.0.0rc4"
    assert loaded.method == "brew"
    raw = json.loads((paths.scope_home / "install.json").read_text(encoding="utf-8"))
    assert set(raw) >= {"version", "method", "cli", "app", "updated_at"}


def test_discover_app_prefers_stamp_then_applications(fake_home: Path, monkeypatch) -> None:
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: True)
    paths = scope_paths()
    paths.ensure()
    app_dir = fake_home / "Applications" / "ScopeBar.app"
    (app_dir / "Contents" / "MacOS").mkdir(parents=True)
    write_stamp(paths, app=app_dir, method="unknown")
    found = discover_app(paths)
    assert found == app_dir


def test_discover_app_uses_home_applications_without_stamp(
    fake_home: Path, monkeypatch
) -> None:
    """Autouse isolation must still find a fake-home ScopeBar.app."""
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: True)
    paths = scope_paths()
    paths.ensure()
    app_dir = fake_home / "Applications" / "ScopeBar.app"
    (app_dir / "Contents" / "MacOS").mkdir(parents=True)
    assert discover_app(paths) == app_dir


def test_discover_app_ignores_host_brew_without_home_app(
    fake_home: Path, monkeypatch
) -> None:
    """Even if /opt/homebrew has ScopeBar, isolated search must miss it."""
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: True)
    paths = scope_paths()
    paths.ensure()
    assert discover_app(paths) is None


def test_default_system_bar_locations_include_host_roots(fake_home: Path) -> None:
    """Production defaults still list brew + /Applications (unchanged)."""
    paths = scope_paths()
    defaults = default_system_bar_locations(paths)
    assert Path("/opt/homebrew/Caskroom/scope-bar") in defaults
    assert Path("/Applications") / APP_NAME in defaults
    assert fake_home / "Applications" / APP_NAME in defaults


def test_parse_bar_search_paths_env(monkeypatch) -> None:
    monkeypatch.delenv("SCOPE_BAR_SEARCH_PATHS", raising=False)
    assert parse_bar_search_paths_env() is None
    monkeypatch.setenv("SCOPE_BAR_SEARCH_PATHS", "")
    assert parse_bar_search_paths_env() == []
    monkeypatch.setenv(
        "SCOPE_BAR_SEARCH_PATHS",
        f"/tmp/a{os.pathsep}/tmp/b",
    )
    assert parse_bar_search_paths_env() == [Path("/tmp/a"), Path("/tmp/b")]


def test_discover_app_none_on_linux(fake_home: Path, monkeypatch) -> None:
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: False)
    paths = scope_paths()
    paths.ensure()
    assert discover_app(paths) is None


def test_launch_app_open_args(fake_home: Path, monkeypatch) -> None:
    seen: list[list[str]] = []

    def fake_open(args, *, timeout=15.0):  # noqa: ANN001
        seen.append(list(args))
        return BarActionResult(True, "ok")

    monkeypatch.setattr("scope.bar.client._run_open", fake_open)
    app = fake_home / "Applications" / "ScopeBar.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    result = launch_app(app, register_login=True)
    assert result.ok
    assert seen and seen[0][:3] == ["open", "-na", str(app)]
    assert REGISTER_LOGIN_ARG in seen[0]
    assert "--args" in seen[0]


def test_unregister_login_item_open_args(fake_home: Path, monkeypatch) -> None:
    seen: list[list[str]] = []

    def fake_open(args, *, timeout=15.0):  # noqa: ANN001
        seen.append(list(args))
        return BarActionResult(True, "ok")

    monkeypatch.setattr("scope.bar.client._run_open", fake_open)
    app = fake_home / "Applications" / "ScopeBar.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    result = unregister_login_item(app)
    assert result.ok
    assert UNREGISTER_LOGIN_ARG in seen[0]
    assert QUIT_ARG in seen[0]


def test_one_next_step_priority() -> None:
    codex = [
        ApplyResult(
            adapter=AdapterId.CODEX,
            profile=ProfileName.BALANCED,
            backup_id="b",
            wrote=[],
        )
    ]
    assert "Codex" in _one_next_step(codex, verify_ok=True, on_macos=True)
    cursor = [
        ApplyResult(
            adapter=AdapterId.CURSOR,
            profile=ProfileName.BALANCED,
            backup_id="b",
            wrote=[],
        )
    ]
    assert "doctor" in _one_next_step(cursor, verify_ok=False, on_macos=True)
    assert "watch" in _one_next_step(cursor, verify_ok=True, on_macos=False)
    assert "keep coding" in _one_next_step(cursor, verify_ok=True, on_macos=True).lower()


def test_init_yes_no_bar_writes_stamp(fake_home: Path, monkeypatch) -> None:
    # Isolate from host agent CLIs on PATH (Beqa Mac). ScopeBar host roots are
    # already blocked by the autouse ``_isolate_scopebar_host_paths`` fixture.
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: False)
    (fake_home / ".cursor").mkdir()
    r = runner.invoke(app, ["init", "-y", "--no-bar"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "verify" in r.stdout.lower()
    assert "scope watch" in r.stdout
    stamp = load_stamp(scope_paths())
    assert stamp is not None
    assert stamp.app is None
    assert stamp.cli
    assert stamp.version


def test_init_macos_launches_bar_with_yes(fake_home: Path, monkeypatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: True)
    app_dir = fake_home / "Applications" / "ScopeBar.app"
    (app_dir / "Contents" / "MacOS").mkdir(parents=True)
    seen: list[list[str]] = []

    def fake_open(args, *, timeout=15.0):  # noqa: ANN001
        seen.append(list(args))
        return BarActionResult(True, "ok")

    monkeypatch.setattr("scope.bar.client._run_open", fake_open)
    (fake_home / ".cursor").mkdir()
    r = runner.invoke(app, ["init", "-y"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "Found ScopeBar" in r.stdout
    assert any(REGISTER_LOGIN_ARG in c for c in seen)
    stamp = load_stamp(scope_paths())
    assert stamp is not None
    assert stamp.app == str(app_dir)


def test_init_linux_mentions_watch_without_no_bar(fake_home: Path, monkeypatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: False)
    (fake_home / ".cursor").mkdir()
    r = runner.invoke(app, ["init", "-y"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "macOS-only" in r.stdout or "scope watch" in r.stdout


def test_uninstall_fake_home_skips_login_item_but_prints_brew(
    fake_home: Path, monkeypatch
) -> None:
    """Fake HOME must not drive host ScopeBar login-item unregister."""
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: True)
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["init", "-y", "--no-bar"]).exit_code == 0
    paths = scope_paths()
    app_dir = fake_home / "Applications" / "ScopeBar.app"
    (app_dir / "Contents" / "MacOS").mkdir(parents=True)
    write_stamp(paths, app=app_dir, method="brew", cli="/opt/homebrew/bin/scope")

    seen: list[list[str]] = []

    def fake_open(args, *, timeout=15.0):  # noqa: ANN001
        seen.append(list(args))
        return BarActionResult(True, "ok")

    monkeypatch.setattr("scope.bar.client._run_open", fake_open)
    u = runner.invoke(app, ["uninstall", "-y"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    assert "skipped scopebar login-item unregister" in u.stdout.lower()
    assert "brew uninstall scope-guard" in u.stdout
    assert "brew uninstall --cask scope-bar" in u.stdout
    assert not any(UNREGISTER_LOGIN_ARG in c for c in seen)


def test_uninstall_real_home_unregisters_login_item(
    fake_home: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: True)
    monkeypatch.setattr(
        "scope.config.paths.is_real_user_home", lambda _home=None: True
    )
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["init", "-y", "--no-bar"]).exit_code == 0
    paths = scope_paths()
    app_dir = fake_home / "Applications" / "ScopeBar.app"
    (app_dir / "Contents" / "MacOS").mkdir(parents=True)
    write_stamp(paths, app=app_dir, method="brew", cli="/opt/homebrew/bin/scope")

    seen: list[list[str]] = []

    def fake_open(args, *, timeout=15.0):  # noqa: ANN001
        seen.append(list(args))
        return BarActionResult(True, "ok")

    monkeypatch.setattr("scope.bar.client._run_open", fake_open)
    u = runner.invoke(app, ["uninstall", "-y"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    assert "asked scopebar to unregister" in u.stdout.lower()
    assert "was not deleted" in u.stdout
    assert any(UNREGISTER_LOGIN_ARG in c for c in seen)


def test_uninstall_no_bar_skips_even_on_real_home(
    fake_home: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: True)
    monkeypatch.setattr(
        "scope.config.paths.is_real_user_home", lambda _home=None: True
    )
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["init", "-y", "--no-bar"]).exit_code == 0
    paths = scope_paths()
    app_dir = fake_home / "Applications" / "ScopeBar.app"
    (app_dir / "Contents" / "MacOS").mkdir(parents=True)
    write_stamp(paths, app=app_dir, method="brew", cli="/opt/homebrew/bin/scope")

    seen: list[list[str]] = []

    def fake_open(args, *, timeout=15.0):  # noqa: ANN001
        seen.append(list(args))
        return BarActionResult(True, "ok")

    monkeypatch.setattr("scope.bar.client._run_open", fake_open)
    u = runner.invoke(app, ["uninstall", "-y", "--no-bar"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    assert "skipped scopebar login-item unregister" in u.stdout.lower()
    assert not any(UNREGISTER_LOGIN_ARG in c for c in seen)


def test_brew_hints_only_for_brew() -> None:
    assert brew_uninstall_hints(method="pipx") == []
    assert any("brew uninstall" in line for line in brew_uninstall_hints(method="brew"))

def test_is_real_user_home_false_under_fake_home(fake_home: Path) -> None:
    from scope.config.paths import is_real_user_home, real_user_home

    assert fake_home.resolve() != real_user_home()
    assert is_real_user_home(fake_home) is False
    assert is_real_user_home(real_user_home()) is True
