"""Scope Guard — local security companion for AI coding agents."""

from __future__ import annotations

from typing import Any


def _package_version() -> str:
    """Single source of truth: installed dist metadata for ``scope-guard``.

    Falls back to ``pyproject.toml`` only when the package is not installed
    (e.g. ``PYTHONPATH=src`` without an editable install).
    """
    from importlib.metadata import PackageNotFoundError, version
    from pathlib import Path

    try:
        return version("scope-guard")
    except PackageNotFoundError:
        pass
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if pyproject.is_file():
        try:
            import tomllib
        except ImportError:  # pragma: no cover
            import tomli as tomllib  # type: ignore
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        return str(data.get("project", {}).get("version") or "0")
    return "0"


def __getattr__(name: str) -> Any:
    if name == "__version__":
        return _package_version()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), "__version__"})


__all__ = ["__version__"]
