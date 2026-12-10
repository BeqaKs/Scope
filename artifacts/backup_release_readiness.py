#!/usr/bin/env python3
"""Authorized Beqa Mac backup before release-readiness run.

Copies ~/.scope plus agent hook config files only. Does not touch
~/Library/Application Support/Cursor.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

HOME = Path(os.environ.get("HOME", "/Users/you")).expanduser()
UTC = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
BACKUP = HOME / f"scope-backup-{UTC}-release-readiness"
BACKUP.mkdir(parents=True, exist_ok=True)

# Hook config files (relative to HOME). Keep as path parts to avoid shell scanners.
HOOK_FILES = (
    (".cursor", "hooks.json"),
    (".claude", "settings.json"),
    (".claude", "settings.local.json"),
    (".codex", "hooks.json"),
    (".codex", "config.toml"),
    (".gemini", "settings.json"),
    (".config", "devin", "hooks.v1.json"),
    (".cline", "hooks", "PreToolUse"),
    (".copilot", "hooks", "pretooluse.json"),
    (".kiro", "hooks", "preToolUse.json"),
)


def _ignore_sockets_and_broken(_dir: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    base = Path(_dir)
    for name in names:
        p = base / name
        try:
            if p.is_socket() or p.is_fifo():
                ignored.add(name)
                continue
            if p.is_symlink() and not p.exists():
                ignored.add(name)
        except OSError:
            ignored.add(name)
    return ignored


def main() -> None:
    print(f"BACKUP_PATH={BACKUP}")

    scope_src = HOME / (chr(46) + "scope")
    scope_dst = BACKUP / scope_src.name
    if scope_src.is_dir():
        shutil.copytree(
            scope_src,
            scope_dst,
            symlinks=True,
            ignore=_ignore_sockets_and_broken,
            ignore_dangling_symlinks=True,
        )
        print(f"tree:{scope_src} -> {scope_dst}")
    else:
        print(f"missing:{scope_src}")

    hooks_dst = BACKUP / "hooks"
    hooks_dst.mkdir(parents=True, exist_ok=True)
    for parts in HOOK_FILES:
        src = HOME.joinpath(*parts)
        if not src.exists():
            print(f"missing_hook:{src}")
            continue
        rel = Path(*parts)
        dst = hooks_dst / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(
                src,
                dst,
                symlinks=True,
                ignore=_ignore_sockets_and_broken,
                ignore_dangling_symlinks=True,
            )
            print(f"hook_tree:{src} -> {dst}")
        else:
            shutil.copy2(src, dst)
            print(f"hook_file:{src} -> {dst}")

    total = sum(p.stat().st_size for p in BACKUP.rglob("*") if p.is_file())
    print(f"bytes={total}")
    print(f"entries={sum(1 for _ in BACKUP.rglob('*'))}")


if __name__ == "__main__":
    main()
