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


def default_system_bar_locations(paths: ScopePaths) -> list[Path]:
    """Production search roots after stamp / ``SCOPE_BAR_APP``.

    Order: Homebrew Caskroom prefixes → ``/Applications`` →
    ``$HOME/Applications`` (and the ``Scope Guard.app`` name variants).
    """
    out: list[Path] = []
    brew_prefixes = [
        Path("/opt/homebrew"),
        Path("/usr/local"),
        Path.home() / "homebrew",
    ]
    # Cask often links into /Applications; Caskroom keeps the real bundle.
    for prefix in brew_prefixes:
        out.append(prefix / "Caskroom" / "scope-bar")
    out.append(Path("/Applications") / APP_NAME)
    out.append(paths.home / "Applications" / APP_NAME)
    out.append(Path("/Applications") / "Scope Guard.app")
    out.append(paths.home / "Applications" / "Scope Guard.app")
    return out


def parse_bar_search_paths_env() -> list[Path] | None:
    """Parse ``SCOPE_BAR_SEARCH_PATHS``.

    ``None`` means the variable is unset (use production defaults). A list
    (possibly empty) means an explicit override — empty disables system roots
    so only stamp / ``SCOPE_BAR_APP`` remain.
    """
    raw = os.environ.get("SCOPE_BAR_SEARCH_PATHS")
    if raw is None:
        return None
    return [Path(part).expanduser() for part in raw.split(os.pathsep) if part.strip()]


def system_bar_locations(paths: ScopePaths) -> list[Path]:
    """System ScopeBar locations (monkeypatchable; see ``SCOPE_BAR_SEARCH_PATHS``).

    When ``SCOPE_BAR_SEARCH_PATHS`` is set (possibly empty), it replaces the
    production roots. Tests monkeypatch this function (or set the env) so a
    host brew / ``/Applications`` install cannot leak into the suite.
    """
    override = parse_bar_search_paths_env()
    if override is not None:
        return override
    return default_system_bar_locations(paths)


def _candidate_app_paths(paths: ScopePaths) -> list[Path]:
    """Ordered discovery: stamp → ``SCOPE_BAR_APP`` → system locations."""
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

    for loc in system_bar_locations(paths):
        add(loc)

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
