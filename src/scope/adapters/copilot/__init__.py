"""GitHub Copilot adapter — preToolUse hooks in ~/.copilot/hooks/scope-guard.json."""

from scope.adapters.copilot.apply import (
    apply_copilot_profile,
    rollback_copilot,
    uninstall_copilot,
)
from scope.adapters.copilot.detect import CopilotLayout, detect_copilot
from scope.adapters.copilot.status import copilot_status_rows

__all__ = [
    "CopilotLayout",
    "apply_copilot_profile",
    "copilot_status_rows",
    "detect_copilot",
    "rollback_copilot",
    "uninstall_copilot",
]
