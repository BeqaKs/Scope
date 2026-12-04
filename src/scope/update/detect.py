"""Detect how the running ``scope`` CLI was installed."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from scope.config.install_stamp import InstallMethod, detect_install_method, load_stamp
from scope.config.paths import ScopePaths

UpdateMethod = Literal["brew", "pipx", "uv", "pip", "editable", "unknown"]

# One-line upgrade hints — Scope never runs these for non-brew installs.
_HINTS: dict[UpdateMethod, str] = {
    "pipx": 'pipx upgrade scope-guard || pipx reinstall "git+https://github.com/BeqaKs/Scope.git"',
    "uv": 'uv tool upgrade scope-guard || uv tool install --force "git+https://github.com/BeqaKs/Scope.git"',
    "pip": 'pip install -U "git+https://github.com/BeqaKs/Scope.git"',
    "editable": 'git pull && pip install -e ".[dev]"',
    "unknown": 'pip install -U "git+https://github.com/BeqaKs/Scope.git"',
}


@dataclass(frozen=True)
class InstallOrigin:
    method: UpdateMethod
    stamp_method: InstallMethod | None
    cli_path: str
    installed_version: str
    checkout_root: Path | None = None
    hint: str | None = None


def resolve_origin(
    paths: ScopePaths,
    *,
    installed_version: str,
    cli_path: Path | None = None,
) -> InstallOrigin:
    """Classify the install for update UX (brew auto-upgrade vs printed hint)."""
    stamp = load_stamp(paths)
    stamp_method = stamp.method if stamp else None
    detected = detect_install_method(cli_path=cli_path)
    method_base: InstallMethod = stamp_method or detected

    checkout = _editable_checkout_root()
    if checkout is not None and method_base in {"venv", "unknown"}:
        hint = f'git -C {checkout} pull && pip install -e ".[dev]"'
        return InstallOrigin(
            method="editable",
            stamp_method=stamp_method,
            cli_path=str(cli_path or _argv_cli()),
            installed_version=installed_version,
            checkout_root=checkout,
            hint=hint,
        )

    mapped = _map_method(method_base)
    if mapped == "pip" and method_base == "venv":
        mapped = "pip"
    hint = None if mapped == "brew" else _HINTS.get(mapped)
    return InstallOrigin(
        method=mapped,
        stamp_method=stamp_method,
        cli_path=str(cli_path or (stamp.cli if stamp and stamp.cli else _argv_cli())),
        installed_version=installed_version,
        checkout_root=None,
        hint=hint,
    )


def _map_method(method: InstallMethod) -> UpdateMethod:
    if method == "brew":
        return "brew"
    if method == "pipx":
        return "pipx"
    if method == "uv":
        return "uv"
    if method == "venv":
        return "pip"
    return "unknown"


def _argv_cli() -> Path:
    return Path(sys.argv[0]).expanduser()


def _editable_checkout_root() -> Path | None:
    """Return the Scope checkout root when this install is an editable/dev tree."""
    if _distribution_editable():
        return _find_project_root(Path(__file__).resolve())

    root = _find_project_root(Path(__file__).resolve())
    if root is None or not (root / ".git").exists():
        return None
    if not _module_inside_checkout(root):
        return None
    # Require the invoking interpreter/CLI to live under this checkout's venv.
    root_res = root.resolve()
    for candidate in (Path(sys.argv[0]).expanduser(), Path(sys.executable)):
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        lower = str(resolved).lower()
        if "/.venv/" not in lower and "/venv/" not in lower:
            continue
        try:
            resolved.relative_to(root_res)
            return root
        except ValueError:
            continue
    return None


def _distribution_editable() -> bool:
    try:
        from importlib.metadata import distribution
    except ImportError:
        return False
    try:
        dist = distribution("scope-guard")
    except Exception:
        return False
    direct = Path(str(dist.locate_file("direct_url.json")))
    # locate_file may return a virtual path; also try dist-info beside it.
    candidates = [direct]
    try:
        for file in dist.files or []:
            if str(file).endswith("direct_url.json"):
                candidates.append(Path(str(dist.locate_file(file))))
    except Exception:
        pass
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        dir_info = data.get("dir_info")
        if isinstance(dir_info, dict) and dir_info.get("editable"):
            return True
    return False


def _find_project_root(start: Path) -> Path | None:
    cur = start if start.is_dir() else start.parent
    for _ in range(8):
        pyproject = cur / "pyproject.toml"
        if pyproject.is_file():
            try:
                text = pyproject.read_text(encoding="utf-8")
            except OSError:
                text = ""
            if 'name = "scope-guard"' in text or "name = 'scope-guard'" in text:
                return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _module_inside_checkout(root: Path) -> bool:
    try:
        import scope as scope_pkg
    except ImportError:
        return False
    try:
        pkg = Path(scope_pkg.__file__ or "").resolve()
    except OSError:
        return False
    try:
        pkg.relative_to(root.resolve())
        return True
    except ValueError:
        return False
