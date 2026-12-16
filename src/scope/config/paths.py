"""Local Scope storage paths.

Respects HOME and optional SCOPE_HOME (for tests). Never assumes a hard-coded
user path — Phase 1 tests must use a temp fake HOME.
"""

from __future__ import annotations

import os
import pwd
from dataclasses import dataclass
from pathlib import Path


def real_user_home() -> Path:
    """Return the account home from the passwd DB (ignores ``$HOME`` overrides)."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir).expanduser().resolve()


def is_real_user_home(home: Path | None = None) -> bool:
    """True when ``home`` (default: current Scope HOME) is the real account home.

    Fake-HOME tests and ``HOME=/tmp/... scope …`` must not drive host ScopeBar
    login-item registration.
    """
    candidate = Path(home or os.environ.get("HOME") or Path.home()).expanduser()
    try:
        return candidate.resolve() == real_user_home()
    except OSError:
        return False


@dataclass(frozen=True)
class ScopePaths:
    home: Path
    scope_home: Path
    state_file: Path
    backups_dir: Path
    hooks_dir: Path
    logs_dir: Path
    cursor_user_dir: Path
    scenarios_dir: Path
    reports_dir: Path

    def ensure(self) -> None:
        """Create ~/.scope tree and lock modes (dirs 0700; see harden_scope_tree)."""
        for path in (
            self.scope_home,
            self.backups_dir,
            self.hooks_dir,
            self.logs_dir,
            self.scenarios_dir,
            self.reports_dir,
        ):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                path.chmod(0o700)
            except OSError:
                pass
        # Best-effort deeper lockdown (files 0600 / launchers 0700).
        try:
            from scope.hardening.permissions import harden_scope_tree

            harden_scope_tree(self)
        except Exception:  # noqa: BLE001
            pass


def scope_paths(*, home: Path | None = None, scope_home: Path | None = None) -> ScopePaths:
    home_path = Path(home or os.environ.get("HOME") or Path.home()).expanduser()
    if scope_home is not None:
        scope_root = Path(scope_home)
    elif os.environ.get("SCOPE_HOME"):
        scope_root = Path(os.environ["SCOPE_HOME"]).expanduser()
    else:
        scope_root = home_path / ".scope"
    return ScopePaths(
        home=home_path,
        scope_home=scope_root,
        state_file=scope_root / "state.json",
        backups_dir=scope_root / "backups",
        hooks_dir=scope_root / "hooks",
        logs_dir=scope_root / "logs",
        cursor_user_dir=home_path / ".cursor",
        scenarios_dir=scope_root / "scenarios",
        reports_dir=scope_root / "reports",
    )
