"""Lock down ~/.scope: dirs 0700, files 0600 (hook launchers/stubs 0755)."""

from __future__ import annotations

import os
from pathlib import Path

from scope.config.paths import ScopePaths
from scope.hardening.chmod_guard import ChmodRefusedError, safe_chmod

DIR_MODE = 0o700
FILE_MODE = 0o600
# Runtime bin/python and ~/.scope/bin shims.
EXEC_MODE = 0o700
# D051: uninstall stubs (and live hook launchers) must stay executable for the
# agent process — use 0755 so a leftover stub never fail-closes Cursor (exit 126).
HOOK_EXEC_MODE = 0o755


def _is_launcher(path: Path) -> bool:
    name = path.name
    if name.startswith("run_") and "guard" in name:
        return True
    if path.suffix == "" and path.parent.name == "hooks":
        # allow-only stubs and module launchers are executable shell scripts
        try:
            head = path.read_bytes()[:2]
        except OSError:
            return False
        return head == b"#!"
    return False


def harden_scope_tree(paths: ScopePaths) -> list[str]:
    """Apply 0700/0600 under scope_home. Returns human notes for changed paths."""
    root = paths.scope_home
    if not root.exists():
        return []
    notes: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dpath = Path(dirpath)
        try:
            mode = dpath.stat().st_mode & 0o777
            if mode != DIR_MODE:
                safe_chmod(dpath, DIR_MODE, paths=paths)
                notes.append(f"dir {dpath} → {DIR_MODE:04o}")
        except (OSError, ChmodRefusedError):
            continue
        # Do not descend into runtime venv site-packages for chmod spam; still
        # lock the runtime root and bin, but skip deep package trees.
        if dpath.name == "runtime" or (
            dpath.parent.name == "runtime" and dpath.name in {"lib", "lib64"}
        ):
            dirnames[:] = [n for n in dirnames if n in {"bin", "lib", "lib64"}]
            if dpath.name in {"lib", "lib64"}:
                dirnames.clear()
        for name in filenames:
            # User-owned custom rules — never rewrite mode/content from harden.
            if name == "rules.toml":
                continue
            fpath = dpath / name
            try:
                want = FILE_MODE
                if _is_launcher(fpath):
                    want = HOOK_EXEC_MODE
                elif dpath.name == "bin" and "runtime" in dpath.parts:
                    want = EXEC_MODE
                # Keep venv python executables runnable.
                if dpath.name == "bin" and name.startswith("python"):
                    want = EXEC_MODE
                cur = fpath.stat().st_mode & 0o777
                if cur != want:
                    safe_chmod(fpath, want, paths=paths)
                    notes.append(f"file {fpath} → {want:04o}")
            except (OSError, ChmodRefusedError):
                continue
    return notes


def permission_problems(paths: ScopePaths) -> list[str]:
    """Return problems when ~/.scope modes are looser than policy."""
    root = paths.scope_home
    if not root.is_dir():
        return ["~/.scope missing"]
    problems: list[str] = []
    try:
        mode = root.stat().st_mode & 0o777
        if mode & 0o077:
            problems.append(f"~/.scope mode {mode:04o} (want 0700)")
    except OSError as exc:
        problems.append(f"cannot stat ~/.scope: {exc}")
        return problems

    sensitive = [
        paths.state_file,
        paths.logs_dir / "activity.jsonl",
        integrity_file(paths),
    ]
    for path in sensitive:
        if not path.is_file():
            continue
        try:
            mode = path.stat().st_mode & 0o777
            if mode & 0o077:
                problems.append(f"{path.name} mode {mode:04o} (want 0600)")
        except OSError:
            continue

    hooks = paths.hooks_dir
    if hooks.is_dir():
        try:
            mode = hooks.stat().st_mode & 0o777
            if mode & 0o077:
                problems.append(f"hooks/ mode {mode:04o} (want 0700)")
        except OSError:
            pass
    return problems


def integrity_file(paths: ScopePaths) -> Path:
    return paths.scope_home / "integrity.json"


def ensure_private_file(path: Path, data: str | bytes) -> None:
    """Write a file and force mode 0600 (only under Scope ownership)."""
    path.parent.mkdir(mode=DIR_MODE, parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_bytes(data)
    try:
        safe_chmod(path, FILE_MODE)
    except (OSError, ChmodRefusedError):
        pass


def mode_octal(path: Path) -> int | None:
    try:
        return path.stat().st_mode & 0o777
    except OSError:
        return None


def is_group_or_world_readable(path: Path) -> bool:
    mode = mode_octal(path)
    if mode is None:
        return False
    return bool(mode & 0o077)
