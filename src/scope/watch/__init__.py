"""``scope watch`` Textual TUI (optional extra: scope-guard[watch])."""

from __future__ import annotations

__all__ = ["run_watch"]


def run_watch(*args, **kwargs):
    from scope.watch.app import run_watch as _run

    return _run(*args, **kwargs)
