"""Cline adapter — PreToolUse hook scripts (CLI global, extension per project)."""

from scope.adapters.cline.apply import apply_cline_profile, rollback_cline, uninstall_cline
from scope.adapters.cline.detect import ClineLayout, detect_cline
from scope.adapters.cline.status import cline_status_rows

__all__ = [
    "ClineLayout",
    "apply_cline_profile",
    "cline_status_rows",
    "detect_cline",
    "rollback_cline",
    "uninstall_cline",
]
