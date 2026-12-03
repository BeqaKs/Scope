"""Devin Local adapter — PreToolUse hooks in ~/.config/devin/config.json."""

from scope.adapters.devin.apply import apply_devin_profile, rollback_devin, uninstall_devin
from scope.adapters.devin.detect import DevinLayout, detect_devin
from scope.adapters.devin.status import devin_status_rows

__all__ = [
    "DevinLayout",
    "apply_devin_profile",
    "detect_devin",
    "devin_status_rows",
    "rollback_devin",
    "uninstall_devin",
]
