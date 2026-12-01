"""Claude Code adapter — PreToolUse hooks in ~/.claude/settings.json."""

from scope.adapters.claude_code.apply import (
    apply_claude_profile,
    rollback_claude,
    uninstall_claude,
)
from scope.adapters.claude_code.detect import ClaudeLayout, detect_claude
from scope.adapters.claude_code.status import claude_status_rows

__all__ = [
    "ClaudeLayout",
    "apply_claude_profile",
    "claude_status_rows",
    "detect_claude",
    "rollback_claude",
    "uninstall_claude",
]
