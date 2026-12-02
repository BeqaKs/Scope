"""~/.scope/install.json — durable CLI/app install stamp (D047)."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from scope import __version__
from scope.config.paths import ScopePaths

InstallMethod = Literal["brew", "pipx", "uv", "venv", "unknown"]

STAMP_NAME = "install.json"


@dataclass
class InstallStamp:
    version: str
    method: InstallMethod
    cli: str
    app: str | None = None
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "method": self.method,
            "cli": self.cli,
            "app": self.app,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InstallStamp:
        method = str(data.get("method") or "unknown")
        if method not in {"brew", "pipx", "uv", "venv", "unknown"}:
            method = "unknown"
        app = data.get("app")
        return cls(
            version=str(data.get("version") or ""),
            method=method,  # type: ignore[arg-type]
            cli=str(data.get("cli") or ""),
            app=str(app) if app else None,
            updated_at=str(data.get("updated_at") or ""),
        )


def stamp_path(paths: ScopePaths) -> Path:
    return paths.scope_home / STAMP_NAME


def load_stamp(paths: ScopePaths) -> InstallStamp | None:
    path = stamp_path(paths)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return InstallStamp.from_dict(data)


def detect_install_method(*, cli_path: Path | None = None) -> InstallMethod:
    """Best-effort install method from the invoking CLI path / environment."""
    raw = str(cli_path or _resolve_cli_path())
    lower = raw.lower()
    if "cellar" in lower or "/opt/homebrew/" in lower or "/usr/local/homebrew/" in lower:
        # Homebrew formula symlink lives in bin/; Cellar is the realpath.
        if "homebrew" in lower or "linuxbrew" in lower or "cellar" in lower:
            return "brew"
    # Realpath may land in Cellar even when argv was /opt/homebrew/bin/scope
    try:
        resolved = str(Path(raw).resolve()).lower()
    except OSError:
        resolved = lower
    if "cellar" in resolved and ("homebrew" in resolved or "linuxbrew" in resolved):
        return "brew"
    if "/opt/homebrew/bin/" in lower or "/usr/local/bin/scope" == lower:
        # Ambiguous local bin — check if brew owns it
        brew = shutil.which("brew")
        if brew and raw:
            return "brew"
    if "pipx" in lower or "/.local/pipx/" in lower:
        return "pipx"
    if "/.local/share/uv/" in lower or "/uv/tools/" in lower:
        return "uv"
    if "/.venv/" in lower or "/venv/" in lower:
        return "venv"
    # Environment hints
    if os.environ.get("PIPX_HOME") and "pipx" in lower:
        return "pipx"
    return "unknown"


def _resolve_cli_path() -> Path:
    argv0 = Path(sys.argv[0]).expanduser()
    if argv0.is_file():
        return argv0
    which = shutil.which("scope")
    if which:
        return Path(which)
    return Path(sys.executable)


def write_stamp(
    paths: ScopePaths,
    *,
    app: Path | str | None = None,
    method: InstallMethod | None = None,
    cli: Path | str | None = None,
    version: str | None = None,
) -> InstallStamp:
    paths.ensure()
    cli_path = Path(cli) if cli else _resolve_cli_path()
    stamp = InstallStamp(
        version=version or __version__,
        method=method or detect_install_method(cli_path=cli_path),
        cli=str(cli_path),
        app=str(app) if app else None,
        updated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    path = stamp_path(paths)
    path.write_text(json.dumps(stamp.to_dict(), indent=2) + "\n", encoding="utf-8")
    return stamp
