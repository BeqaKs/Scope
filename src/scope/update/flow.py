"""Orchestrate ``scope update`` / ``scope update --check``."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field

from scope import __version__
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.update.brew import (
    BrewError,
    BrewUpgradeReport,
    ensure_github_api_token,
    query_versions,
    upgrade_brew,
)
from scope.update.detect import InstallOrigin, resolve_origin
from scope.verification.doctor import DoctorCheck

WhichFn = Callable[[str], str | None]
RunFn = Callable[..., subprocess.CompletedProcess[str]]


@dataclass
class UpdateResult:
    ok: bool
    check_only: bool
    origin: InstallOrigin
    message: str
    brew_report: BrewUpgradeReport | None = None
    available_version: str | None = None
    hook_notes: list[str] = field(default_factory=list)
    doctor_checks: list[DoctorCheck] = field(default_factory=list)
    failed_command: list[str] | None = None
    token_error: str | None = None


def run_update(
    paths: ScopePaths,
    *,
    check_only: bool = False,
    assume_yes: bool = False,
    confirm: Callable[[str], bool] | None = None,
    which: WhichFn = shutil.which,
    run: RunFn | None = None,
    env: dict[str, str] | None = None,
) -> UpdateResult:
    """Detect install method, upgrade (brew only) or print a hint, refresh hooks."""
    origin = resolve_origin(paths, installed_version=__version__)
    environ = dict(env if env is not None else os.environ)

    if origin.method == "brew":
        return _run_brew_path(
            paths,
            origin=origin,
            check_only=check_only,
            assume_yes=assume_yes,
            confirm=confirm,
            which=which,
            run=run,
            env=environ,
        )

    return _run_manual_path(
        paths,
        origin=origin,
        check_only=check_only,
        assume_yes=assume_yes,
        confirm=confirm,
    )


def _run_brew_path(
    paths: ScopePaths,
    *,
    origin: InstallOrigin,
    check_only: bool,
    assume_yes: bool,
    confirm: Callable[[str], bool] | None,
    which: WhichFn,
    run: RunFn | None,
    env: dict[str, str],
) -> UpdateResult:
    brew_env, token_error = ensure_github_api_token(env, which=which, run=run)
    if token_error:
        return UpdateResult(
            ok=False,
            check_only=check_only,
            origin=origin,
            message=token_error,
            token_error=token_error,
            failed_command=["brew"],
        )

    try:
        versions = query_versions(env=brew_env, which=which, run=run)
    except BrewError as exc:
        return UpdateResult(
            ok=False,
            check_only=check_only,
            origin=origin,
            message=str(exc),
            failed_command=exc.command or ["brew"],
            available_version=None,
        )

    available = versions.available
    if check_only:
        if versions.outdated or versions.cask_outdated:
            msg = (
                f"Update available: scope-guard {versions.installed} → {available}"
                + (
                    f"; scope-bar {versions.cask_installed_version} → {versions.cask_available}"
                    if versions.cask_installed and versions.cask_outdated
                    else ""
                )
            )
        else:
            msg = f"Up to date: scope-guard {versions.installed}"
            if versions.cask_installed:
                msg += f"; scope-bar {versions.cask_installed_version or 'installed'}"
        return UpdateResult(
            ok=True,
            check_only=True,
            origin=origin,
            message=msg,
            available_version=available,
            brew_report=None,
        )

    prompt = (
        f"Upgrade Scope via Homebrew "
        f"(scope-guard {versions.installed} → {available or versions.installed})?"
    )
    if not assume_yes:
        ok = True if confirm is None else confirm(prompt)
        if not ok:
            return UpdateResult(
                ok=True,
                check_only=False,
                origin=origin,
                message="Cancelled.",
                available_version=available,
            )

    from scope.bar.client import discover_app, launch_app, quit_app, scopebar_process_running

    def _running() -> bool:
        return scopebar_process_running(run=run or subprocess.run)

    def _quit() -> bool:
        app = discover_app(paths)
        if app is None:
            return False
        return quit_app(app).ok

    def _relaunch() -> bool:
        app = discover_app(paths)
        if app is None:
            return False
        return launch_app(app).ok

    try:
        report = upgrade_brew(
            env=brew_env,
            which=which,
            run=run,
            scopebar_running=_running,
            quit_scopebar=_quit,
            relaunch_scopebar=_relaunch,
        )
    except BrewError as exc:
        return UpdateResult(
            ok=False,
            check_only=False,
            origin=origin,
            message=str(exc),
            failed_command=exc.command or ["brew"],
            available_version=available,
        )

    hooks, doctor = _refresh_hooks_and_doctor(paths)
    if report.already_latest:
        message = f"Already up to date (scope-guard {report.versions.installed})."
    else:
        message = f"Updated to scope-guard {report.versions.installed}."
    return UpdateResult(
        ok=True,
        check_only=False,
        origin=origin,
        message=message,
        brew_report=report,
        available_version=report.versions.available,
        hook_notes=hooks,
        doctor_checks=doctor,
    )


def _run_manual_path(
    paths: ScopePaths,
    *,
    origin: InstallOrigin,
    check_only: bool,
    assume_yes: bool,
    confirm: Callable[[str], bool] | None,
) -> UpdateResult:
    label = {
        "pipx": "pipx",
        "uv": "uv tool",
        "pip": "pip/venv",
        "editable": "editable checkout",
        "unknown": "unknown install",
    }.get(origin.method, origin.method)
    if not origin.hint:
        origin = InstallOrigin(
            method=origin.method,
            stamp_method=origin.stamp_method,
            cli_path=origin.cli_path,
            installed_version=origin.installed_version,
            checkout_root=origin.checkout_root,
            hint='pip install -U "git+https://github.com/BeqaKs/Scope.git"',
        )

    if check_only:
        return UpdateResult(
            ok=True,
            check_only=True,
            origin=origin,
            message=(
                f"Installed {origin.installed_version} via {label}. "
                "Auto-update is Homebrew-only — use the command below."
            ),
            available_version=None,
        )

    prompt = f"Print the {label} upgrade command and refresh managed hooks?"
    if not assume_yes:
        ok = True if confirm is None else confirm(prompt)
        if not ok:
            return UpdateResult(
                ok=True,
                check_only=False,
                origin=origin,
                message="Cancelled.",
            )

    hooks, doctor = _refresh_hooks_and_doctor(paths)
    return UpdateResult(
        ok=True,
        check_only=False,
        origin=origin,
        message="Printed the upgrade command below; managed hooks refreshed.",
        hook_notes=hooks,
        doctor_checks=doctor,
    )


def _refresh_hooks_and_doctor(
    paths: ScopePaths,
) -> tuple[list[str], list[DoctorCheck]]:
    """Idempotent repair path — never mutates user rules.toml content."""
    from scope.hardening.integrity import repair_integrity
    from scope.hardening.permissions import harden_scope_tree
    from scope.verification.doctor import run_doctor

    notes: list[str] = []
    if load_state(paths) is None:
        notes.append("Scope hooks not installed yet — run scope init")
        return notes, []

    notes.extend(repair_integrity(paths, rebuild_runtime=False))
    harden_scope_tree(paths)
    checks = run_doctor(paths)
    return notes, checks
