"""Refuse chmod on paths outside ~/.scope and Scope-owned agent configs.

A prior cleanup mistakenly cleared the exec bit on Homebrew Cellar Python.
Scope must never chmod Cellar, system Python, or other third-party trees.
"""

from __future__ import annotations

from pathlib import Path

from scope.config.paths import ScopePaths, scope_paths

# Relative to $HOME — agent config files Scope apply/uninstall may lock/unlock.
_OWNED_HOME_PREFIXES = (
    ".scope/",
    ".cursor/",
    ".claude/",
    ".codex/",
    ".gemini/",
    ".copilot/",
    ".kiro/",
    ".cline/",
    ".config/devin/",
    ".local/bin/",  # optional scope-*-guard symlinks / launchers
)


class ChmodRefusedError(PermissionError):
    """Raised when Scope refuses to chmod a path outside its ownership boundary."""


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def is_scope_chmod_allowed(path: Path, *, paths: ScopePaths | None = None) -> bool:
    """True when ``path`` is under ~/.scope or a Scope-owned agent config tree."""
    sp = paths or scope_paths()
    target = Path(path)
    if _is_under(target, sp.scope_home):
        return True
    home = sp.home.resolve()
    try:
        rel = target.resolve().relative_to(home).as_posix()
    except (OSError, ValueError):
        return False
    # Exact home is never a chmod target we own as a file.
    if not rel or rel == ".":
        return False
    return any(rel == p.rstrip("/") or rel.startswith(p) for p in _OWNED_HOME_PREFIXES)


def assert_scope_chmod_allowed(path: Path, *, paths: ScopePaths | None = None) -> None:
    if is_scope_chmod_allowed(path, paths=paths):
        return
    raise ChmodRefusedError(
        f"Scope refuses to chmod outside ~/.scope and owned agent configs: {path}"
    )


def safe_chmod(path: Path, mode: int, *, paths: ScopePaths | None = None) -> None:
    """chmod only when allowed; raises ChmodRefusedError otherwise."""
    assert_scope_chmod_allowed(path, paths=paths)
    path.chmod(mode)
