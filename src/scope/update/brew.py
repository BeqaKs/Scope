"""Homebrew upgrade path for ``scope-guard`` / ``scope-bar``."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

RunFn = Callable[..., subprocess.CompletedProcess[str]]
WhichFn = Callable[[str], str | None]


class BrewError(Exception):
    """Readable brew/subprocess failure (never a traceback to the user)."""

    def __init__(self, message: str, *, command: list[str] | None = None) -> None:
        super().__init__(message)
        self.command = list(command or [])


@dataclass
class BrewVersions:
    installed: str
    available: str | None
    outdated: bool
    cask_installed: bool
    cask_outdated: bool = False
    cask_installed_version: str | None = None
    cask_available: str | None = None


@dataclass
class BrewUpgradeReport:
    updated_formula: bool
    updated_cask: bool
    already_latest: bool
    versions: BrewVersions
    notes: list[str] = field(default_factory=list)
    scopebar_was_running: bool = False
    scopebar_relaunched: bool = False


def ensure_github_api_token(
    env: Mapping[str, str] | None = None,
    *,
    which: WhichFn = shutil.which,
    run: RunFn | None = None,
) -> tuple[dict[str, str], str | None]:
    """Return env for brew subprocesses, injecting a token from ``gh`` when needed.

    Never logs or returns the token value for display — callers must not print it.
    Second return is an error message when no token can be obtained.
    """
    base = dict(env if env is not None else os.environ)
    if base.get("HOMEBREW_GITHUB_API_TOKEN", "").strip():
        return base, None

    gh = which("gh")
    if not gh:
        return base, (
            "HOMEBREW_GITHUB_API_TOKEN is unset and `gh` was not found. "
            "The beqaks/tap formula downloads private GitHub Release assets, "
            "so brew needs a token with `repo` scope. Fix: "
            "`export HOMEBREW_GITHUB_API_TOKEN=$(gh auth token)` "
            "after `gh auth login`, or set the token in your shell profile."
        )

    runner = run or _default_run
    try:
        proc = runner(
            [gh, "auth", "token"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return base, (
            f"Could not read a GitHub token from `gh auth token` ({exc}). "
            "Set HOMEBREW_GITHUB_API_TOKEN yourself, then retry."
        )
    token = (proc.stdout or "").strip()
    if proc.returncode != 0 or not token:
        err = (proc.stderr or "").strip() or f"exit {proc.returncode}"
        # Never include stdout (token) in the message.
        return base, (
            f"`gh auth token` failed ({err}). "
            "Run `gh auth login`, or export HOMEBREW_GITHUB_API_TOKEN with repo scope."
        )
    out = dict(base)
    out["HOMEBREW_GITHUB_API_TOKEN"] = token
    return out, None


def brew_bin(*, which: WhichFn = shutil.which) -> str:
    path = which("brew")
    if not path:
        raise BrewError("`brew` was not found on PATH.", command=["brew"])
    return path


def query_versions(
    *,
    env: Mapping[str, str],
    which: WhichFn = shutil.which,
    run: RunFn | None = None,
) -> BrewVersions:
    """Installed vs available for formula (+ cask when present)."""
    runner = run or _default_run
    brew = brew_bin(which=which)
    installed = _formula_version(brew, env=env, run=runner) or "unknown"
    outdated = _formula_outdated(brew, env=env, run=runner)
    available = installed
    if outdated:
        available = _formula_available(brew, env=env, run=runner) or "newer"
    cask_installed = _cask_installed(brew, env=env, run=runner)
    cask_outdated = False
    cask_ver = None
    cask_avail = None
    if cask_installed:
        cask_ver = _cask_version(brew, env=env, run=runner)
        cask_outdated = _cask_outdated(brew, env=env, run=runner)
        cask_avail = cask_ver
        if cask_outdated:
            cask_avail = _cask_available(brew, env=env, run=runner) or "newer"
    return BrewVersions(
        installed=installed,
        available=available,
        outdated=outdated,
        cask_installed=cask_installed,
        cask_outdated=cask_outdated,
        cask_installed_version=cask_ver,
        cask_available=cask_avail,
    )


def upgrade_brew(
    *,
    env: Mapping[str, str],
    which: WhichFn = shutil.which,
    run: RunFn | None = None,
    scopebar_running: Callable[[], bool] | None = None,
    quit_scopebar: Callable[[], bool] | None = None,
    relaunch_scopebar: Callable[[], bool] | None = None,
) -> BrewUpgradeReport:
    """``brew update`` then upgrade formula (and cask if installed)."""
    runner = run or _default_run
    brew = brew_bin(which=which)
    notes: list[str] = []
    versions = query_versions(env=env, which=which, run=runner)

    _run_brew([brew, "update"], env=env, run=runner, label="brew update")
    notes.append("brew update")

    # Re-query after tap refresh.
    versions = query_versions(env=env, which=which, run=runner)
    updated_formula = False
    if versions.outdated:
        _run_brew(
            [brew, "upgrade", "scope-guard"],
            env=env,
            run=runner,
            label="brew upgrade scope-guard",
        )
        updated_formula = True
        notes.append("brew upgrade scope-guard")
    else:
        notes.append("scope-guard already up to date")

    updated_cask = False
    was_running = False
    relaunched = False
    if versions.cask_installed:
        was_running = bool(scopebar_running() if scopebar_running else False)
        if versions.cask_outdated or updated_formula:
            if was_running and quit_scopebar:
                if quit_scopebar():
                    notes.append("quit ScopeBar")
                else:
                    notes.append("could not quit ScopeBar cleanly")
            _run_brew(
                [brew, "upgrade", "--cask", "scope-bar"],
                env=env,
                run=runner,
                label="brew upgrade --cask scope-bar",
                allow_already_latest=True,
            )
            updated_cask = True
            notes.append("brew upgrade --cask scope-bar")
            if was_running and relaunch_scopebar:
                relaunched = bool(relaunch_scopebar())
                notes.append("relaunched ScopeBar" if relaunched else "ScopeBar relaunch skipped")
        else:
            notes.append("scope-bar already up to date")
    else:
        notes.append("scope-bar cask not installed — skipped")

    already = not updated_formula and not updated_cask
    versions = query_versions(env=env, which=which, run=runner)
    return BrewUpgradeReport(
        updated_formula=updated_formula,
        updated_cask=updated_cask,
        already_latest=already,
        versions=versions,
        notes=notes,
        scopebar_was_running=was_running,
        scopebar_relaunched=relaunched,
    )


def _run_brew(
    cmd: list[str],
    *,
    env: Mapping[str, str],
    run: RunFn,
    label: str,
    allow_already_latest: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        proc = run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=600,
            env=dict(env),
        )
    except subprocess.TimeoutExpired as exc:
        raise BrewError(f"`{label}` timed out.", command=cmd) from exc
    except OSError as exc:
        raise BrewError(f"`{label}` failed to start: {exc}", command=cmd) from exc

    if proc.returncode == 0:
        return proc

    combined = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
    low = combined.lower()
    if allow_already_latest and (
        "already installed" in low
        or "already up-to-date" in low
        or "already up to date" in low
    ):
        return proc

    # Redact any accidental token echo from brew diagnostics.
    safe = _redact_secrets(combined, env.get("HOMEBREW_GITHUB_API_TOKEN", ""))
    detail = safe.splitlines()[-1] if safe else f"exit {proc.returncode}"
    raise BrewError(
        f"`{label}` failed: {detail}",
        command=cmd,
    )


def _redact_secrets(text: str, token: str) -> str:
    if not token:
        return text
    return text.replace(token, "<redacted>")


def _formula_version(brew: str, *, env: Mapping[str, str], run: RunFn) -> str | None:
    proc = run(
        [brew, "list", "--versions", "scope-guard"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(env),
    )
    if proc.returncode != 0:
        return None
    # e.g. "scope-guard 1.0.0rc3"
    parts = (proc.stdout or "").strip().split()
    if len(parts) >= 2:
        return parts[1]
    return None


def _formula_outdated(brew: str, *, env: Mapping[str, str], run: RunFn) -> bool:
    proc = run(
        [brew, "outdated", "--quiet", "scope-guard"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(env),
    )
    return bool((proc.stdout or "").strip())


def _formula_available(brew: str, *, env: Mapping[str, str], run: RunFn) -> str | None:
    proc = run(
        [brew, "info", "--json=v2", "scope-guard"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(env),
    )
    if proc.returncode != 0:
        return None
    return _parse_brew_json_version(proc.stdout or "", kind="formula")


def _cask_installed(brew: str, *, env: Mapping[str, str], run: RunFn) -> bool:
    proc = run(
        [brew, "list", "--cask", "scope-bar"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(env),
    )
    return proc.returncode == 0


def _cask_outdated(brew: str, *, env: Mapping[str, str], run: RunFn) -> bool:
    proc = run(
        [brew, "outdated", "--cask", "--quiet", "scope-bar"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(env),
    )
    return bool((proc.stdout or "").strip())


def _cask_version(brew: str, *, env: Mapping[str, str], run: RunFn) -> str | None:
    proc = run(
        [brew, "list", "--cask", "--versions", "scope-bar"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(env),
    )
    if proc.returncode != 0:
        return None
    parts = (proc.stdout or "").strip().split()
    if len(parts) >= 2:
        return parts[1]
    return None


def _cask_available(brew: str, *, env: Mapping[str, str], run: RunFn) -> str | None:
    proc = run(
        [brew, "info", "--json=v2", "--cask", "scope-bar"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(env),
    )
    if proc.returncode != 0:
        return None
    return _parse_brew_json_version(proc.stdout or "", kind="cask")


def _parse_brew_json_version(raw: str, *, kind: str) -> str | None:
    import json

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    key = "formulae" if kind == "formula" else "casks"
    items = data.get(key) if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return None
    item = items[0]
    if not isinstance(item, dict):
        return None
    # Prefer versions.stable for formulae; version for casks.
    versions = item.get("versions")
    if isinstance(versions, dict) and versions.get("stable"):
        return str(versions["stable"])
    if item.get("version"):
        return str(item["version"])
    return None


def _default_run(*args, **kwargs):  # noqa: ANN002, ANN003
    return subprocess.run(*args, **kwargs)
