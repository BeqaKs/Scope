"""Kiro adapter — PreToolUse hooks in ~/.kiro/hooks/scope-guard.json."""

from scope.adapters.kiro.apply import apply_kiro_profile, rollback_kiro, uninstall_kiro
from scope.adapters.kiro.detect import KiroLayout, detect_kiro
from scope.adapters.kiro.status import kiro_status_rows

__all__ = [
    "KiroLayout",
    "apply_kiro_profile",
    "detect_kiro",
    "kiro_status_rows",
    "rollback_kiro",
    "uninstall_kiro",
]
