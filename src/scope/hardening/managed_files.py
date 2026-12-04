"""Defense-in-depth for Scope-managed agent hook files (D065).

Hook policy is string/token based and cannot see runtime path construction
(``chr(46)+"cursor"``, ``printf`` hex, env indirection). After a live Mac
bypass overwrote ``~/.cursor/hooks.json``, managed hook configs are written
owner-read-only (``0444``) so an undetected shell still fails at the OS
unless it can ``chmod`` first (and literal ``chmod`` on protected paths is
already denied).

All chmod here goes through :mod:`scope.hardening.chmod_guard` so Scope never
touches Homebrew Cellar / system Python / unrelated trees.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scope.hardening.chmod_guard import ChmodRefusedError, safe_chmod

# Owner read-only; group/other none. Scope unlocks before rewriting.
MANAGED_READONLY_MODE = 0o444
# Temporary mode while Scope rewrites a managed file.
MANAGED_REWRITE_MODE = 0o600


def unlock_for_write(path: Path) -> None:
    """Best-effort chmod u+w so an existing 0444 managed file can be replaced."""
    if not path.exists():
        return
    try:
        safe_chmod(path, MANAGED_REWRITE_MODE)
    except (OSError, ChmodRefusedError):
        # macOS uchg / SIP / ownership / out-of-bounds — caller write will surface.
        pass


def lock_managed(path: Path, *, mode: int = MANAGED_READONLY_MODE) -> None:
    try:
        safe_chmod(path, mode)
    except (OSError, ChmodRefusedError):
        pass


def write_managed_text(
    path: Path,
    text: str,
    *,
    mode: int = MANAGED_READONLY_MODE,
) -> None:
    """Write text then lock the file to ``mode`` (default owner-read-only)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    unlock_for_write(path)
    path.write_text(text, encoding="utf-8")
    lock_managed(path, mode=mode)


def write_managed_json(
    path: Path,
    data: dict[str, Any],
    *,
    mode: int = MANAGED_READONLY_MODE,
) -> None:
    write_managed_text(path, json.dumps(data, indent=2) + "\n", mode=mode)


def is_managed_readonly(path: Path) -> bool:
    try:
        return (path.stat().st_mode & 0o777) == MANAGED_READONLY_MODE
    except OSError:
        return False


def managed_writable_problem(path: Path) -> str | None:
    """Return a doctor note when a Scope-owned hook file is still writable."""
    if not path.is_file():
        return None
    try:
        mode = path.stat().st_mode & 0o777
    except OSError as exc:
        return f"cannot stat {path.name}: {exc}"
    # Any write bit is a residual risk after D065 (0444/0400 are both fine).
    if mode & 0o222:
        return f"{path} mode {mode:04o} is writable (want {MANAGED_READONLY_MODE:04o})"
    return None
