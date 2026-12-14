"""Antigravity CLI adapter — PreToolUse hooks in ~/.gemini/config/hooks.json."""

from scope.adapters.antigravity.apply import (
    apply_antigravity_profile,
    rollback_antigravity,
    uninstall_antigravity,
)
from scope.adapters.antigravity.detect import AntigravityLayout, detect_antigravity
from scope.adapters.antigravity.status import antigravity_status_rows

__all__ = [
    "AntigravityLayout",
    "apply_antigravity_profile",
    "antigravity_status_rows",
    "detect_antigravity",
    "rollback_antigravity",
    "uninstall_antigravity",
]
