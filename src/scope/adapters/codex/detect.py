"""Detect Codex CLI and/or app via ~/.codex — report both honestly."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.config.paths import ScopePaths

# Common macOS app locations (presence only; never launched from here).
_APP_CANDIDATES = (
    Path("/Applications/Codex.app"),
    Path("/Applications/ChatGPT Codex.app"),
    Path.home() / "Applications" / "Codex.app",
)


@dataclass(frozen=True)
class CodexLayout:
    user_dir: Path
    config_path: Path
    hooks_path: Path
    present: bool
    cli_path: Path | None
    cli_version: str | None
    app_path: Path | None

    @property
    def has_cli(self) -> bool:
        return self.cli_path is not None

    @property
    def has_app(self) -> bool:
        return self.app_path is not None


def _find_cli() -> tuple[Path | None, str | None]:
    import subprocess

    which = shutil.which("codex")
    if not which:
        return None, None
    path = Path(which)
    try:
        proc = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return path, None
    out = (proc.stdout or proc.stderr or "").strip()
    return path, (out.split("\n")[0][:120] if out else None)


def _find_app(home: Path) -> Path | None:
    candidates = [
        Path("/Applications/Codex.app"),
        Path("/Applications/ChatGPT Codex.app"),
        home / "Applications" / "Codex.app",
    ]
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def detect_codex(paths: ScopePaths) -> CodexLayout:
    user_dir = paths.home / ".codex"
    config_path = user_dir / "config.toml"
    hooks_path = user_dir / "hooks.json"
    cli, version = _find_cli()
    app = _find_app(paths.home)
    present = user_dir.is_dir() or config_path.is_file() or cli is not None or app is not None
    return CodexLayout(
        user_dir=user_dir,
        config_path=config_path,
        hooks_path=hooks_path,
        present=present,
        cli_path=cli,
        cli_version=version,
        app_path=app,
    )
