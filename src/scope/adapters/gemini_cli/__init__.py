"""Gemini CLI adapter — BeforeTool hooks in ~/.gemini/settings.json."""

from scope.adapters.gemini_cli.apply import (
    apply_gemini_profile,
    rollback_gemini,
    uninstall_gemini,
)
from scope.adapters.gemini_cli.detect import GeminiLayout, detect_gemini
from scope.adapters.gemini_cli.status import gemini_status_rows

__all__ = [
    "GeminiLayout",
    "apply_gemini_profile",
    "detect_gemini",
    "gemini_status_rows",
    "rollback_gemini",
    "uninstall_gemini",
]
