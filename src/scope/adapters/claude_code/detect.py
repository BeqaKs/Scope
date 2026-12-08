"""Detect Claude Code CLI and ~/.claude without modifying anything."""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scope.config.paths import ScopePaths

# status/doctor both probe --version; cache briefly within one process.
_VERSION_TTL_SEC = 60.0
_version_cache: dict[str, tuple[float, str | None]] = {}


@dataclass(frozen=True)
class ClaudeLayout:
    user_dir: Path
    settings_path: Path
    present: bool
    cli_path: Path | None
    cli_version: str | None

    def read_settings(self) -> dict[str, Any] | None:
        if not self.settings_path.is_file():
            return None
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None


def _find_claude_cli(home: Path) -> tuple[Path | None, str | None]:
    candidates: list[Path] = []
    which = shutil.which("claude")
    if which:
        candidates.append(Path(which))
    local = home / ".local" / "bin" / "claude"
    if local.is_file():
        candidates.append(local)
    for cand in candidates:
        if cand.is_file():
            version = _probe_version(cand)
            return cand, version
    return None, None


def _probe_version(cli: Path) -> str | None:
    import subprocess

    key = str(cli)
    now = time.monotonic()
    hit = _version_cache.get(key)
    if hit is not None and now - hit[0] < _VERSION_TTL_SEC:
        return hit[1]
    try:
        proc = subprocess.run(
            [str(cli), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        _version_cache[key] = (now, None)
        return None
    out = (proc.stdout or proc.stderr or "").strip()
    version = out.split("\n")[0][:120] if out else None
    _version_cache[key] = (now, version)
    return version


def detect_claude(paths: ScopePaths) -> ClaudeLayout:
    user_dir = paths.home / ".claude"
    settings = user_dir / "settings.json"
    cli, version = _find_claude_cli(paths.home)
    present = user_dir.is_dir() or settings.is_file() or cli is not None
    return ClaudeLayout(
        user_dir=user_dir,
        settings_path=settings,
        present=present,
        cli_path=cli,
        cli_version=version,
    )
