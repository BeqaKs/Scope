"""Discover and control ScopeBar.app (macOS). Linux/Windows: no-op helpers.

CLI → app contract (Swift must implement — see docs/design/DISTRIBUTION.md):

Launch + register login item::

    open -na /path/to/ScopeBar.app --args --register-login-item

Unregister login item (uninstall)::

    open -na /path/to/ScopeBar.app --args --unregister-login-item --quit

Optional URL scheme (same semantics)::

    open "scopebar://register-login-item"
    open "scopebar://unregister-login-item"

Activity payload (read by ScopeBar from ``~/.scope/logs/activity.jsonl``):
policy events may include ``rule_id`` (``fs.custom_protected`` /
``fs.custom_warn``) and ``rule_name`` for user protect rules (D071). Swift UI
for managing rules is a follow-up; the feed already receives the fields.
"""

from __future__ import annotations

import os
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path

from scope.config.install_stamp import load_stamp
from scope.config.paths import ScopePaths

APP_NAME = "ScopeBar.app"
BUNDLE_NAME = "ScopeBar"

# Argv flags the Swift app must honor (order-independent).
REGISTER_LOGIN_ARG = "--register-login-item"
UNREGISTER_LOGIN_ARG = "--unregister-login-item"
QUIT_ARG = "--quit"

URL_SCHEME = "scopebar"
URL_REGISTER = f"{URL_SCHEME}://register-login-item"
URL_UNREGISTER = f"{URL_SCHEME}://unregister-login-item"


@dataclass(frozen=True)
class BarActionResult:
    ok: bool
    detail: str
    app: Path | None = None


def is_macos() -> bool:
    return platform.system() == "Darwin"


def _candidate_app_paths(paths: ScopePaths) -> list[Path]:
    """Ordered discovery: stamp → env → brew prefixes → Applications."""
    out: list[Path] = []
    seen: set[str] = set()

    def add(p: Path | None) -> None:
        if p is None:
            return
        key = str(p)
        if key in seen:
            return
        seen.add(key)
        out.append(p)

    stamp = load_stamp(paths)
    if stamp and stamp.app:
        add(Path(stamp.app))

    env = os.environ.get("SCOPE_BAR_APP", "").strip()
    if env:
        add(Path(env).expanduser())

    home = paths.home
    brew_prefixes = [
        Path("/opt/homebrew"),
        Path("/usr/local"),
        Path.home() / "homebrew",
    ]
    # Cask often links into /Applications; Cellar/Caskroom keeps the real bundle.
    for prefix in brew_prefixes:
        add(prefix / "Caskroom" / "scope-bar")
        # Newest version dir is discovered by globbing below

    add(Path("/Applications") / APP_NAME)
    add(home / "Applications" / APP_NAME)
    add(Path("/Applications") / "Scope Guard.app")  # CFBundleName variant
    add(home / "Applications" / "Scope Guard.app")

    # Expand Caskroom versioned dirs: .../Caskroom/scope-bar/<ver>/ScopeBar.app
    expanded: list[Path] = []
    for cand in out:
        if cand.name == "scope-bar" and cand.is_dir():
            for child in sorted(cand.glob(f"*/{APP_NAME}"), reverse=True):
                expanded.append(child)
        else:
            expanded.append(cand)
    return expanded


def discover_app(paths: ScopePaths) -> Path | None:
    """Return the first existing ScopeBar.app bundle, or None."""
    if not is_macos():
        return None
    for cand in _candidate_app_paths(paths):
        if cand.is_dir() and (cand / "Contents" / "MacOS").is_dir():
            return cand
        # Allow a bare path that exists as .app even without full Contents in tests
        if cand.suffix == ".app" and cand.exists():
            return cand
    return None


def _run_open(args: list[str], *, timeout: float = 15.0) -> BarActionResult:
    try:
        proc = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return BarActionResult(False, "`open` not found (not macOS?)")
    except subprocess.TimeoutExpired:
        return BarActionResult(False, "`open` timed out")
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        return BarActionResult(False, err)
    return BarActionResult(True, "ok")


def launch_app(
    app: Path,
    *,
    register_login: bool = False,
) -> BarActionResult:
    """Launch ScopeBar via ``open -na <app> [--args …]``."""
    cmd = ["open", "-na", str(app)]
    if register_login:
        cmd.extend(["--args", REGISTER_LOGIN_ARG])
    result = _run_open(cmd)
    return BarActionResult(result.ok, result.detail, app=app)


def unregister_login_item(app: Path) -> BarActionResult:
    """Ask ScopeBar to unregister its login item, then quit."""
    cmd = ["open", "-na", str(app), "--args", UNREGISTER_LOGIN_ARG, QUIT_ARG]
    result = _run_open(cmd)
    return BarActionResult(result.ok, result.detail, app=app)


def quit_app(app: Path) -> BarActionResult:
    """Ask a running ScopeBar instance to quit."""
    cmd = ["open", "-na", str(app), "--args", QUIT_ARG]
    result = _run_open(cmd)
    return BarActionResult(result.ok, result.detail, app=app)


def scopebar_process_running(*, run=subprocess.run) -> bool:  # noqa: ANN001
    """True when a ScopeBar process is alive (best-effort, macOS)."""
    if not is_macos():
        return False
    try:
        proc = run(
            ["pgrep", "-f", "ScopeBar.app"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and bool((proc.stdout or "").strip())


def brew_uninstall_hints(*, method: str) -> list[str]:
    """Printed lines — never executed by Scope itself."""
    if method != "brew":
        return []
    return [
        "To remove the Homebrew packages:",
        "  brew uninstall scope-guard",
        "  brew uninstall --cask scope-bar",
    ]
