"""Codex adapter — sandbox/approval in ~/.codex/config.toml + optional hooks."""

from scope.adapters.codex.apply import apply_codex_profile, rollback_codex, uninstall_codex
from scope.adapters.codex.detect import CodexLayout, detect_codex
from scope.adapters.codex.status import codex_status_rows

__all__ = [
    "CodexLayout",
    "apply_codex_profile",
    "codex_status_rows",
    "detect_codex",
    "rollback_codex",
    "uninstall_codex",
]
