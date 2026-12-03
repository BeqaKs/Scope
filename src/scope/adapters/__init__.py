"""Agent adapters — Cursor, Claude Code, Codex, Devin, Cline, Gemini CLI, Copilot, Kiro."""

from scope.adapters.base import (
    ADAPTER_CLI_NAMES,
    ADAPTER_DISPLAY_NAMES,
    AdapterId,
    AgentAdapter,
    ApplyResult,
    DetectResult,
    RollbackResult,
    StatusRow,
    format_status_table,
    parse_adapter_id,
    parse_adapter_ids,
)
from scope.adapters.registry import get_adapter, list_adapters

__all__ = [
    "ADAPTER_CLI_NAMES",
    "ADAPTER_DISPLAY_NAMES",
    "AdapterId",
    "AgentAdapter",
    "ApplyResult",
    "DetectResult",
    "RollbackResult",
    "StatusRow",
    "format_status_table",
    "get_adapter",
    "list_adapters",
    "parse_adapter_id",
    "parse_adapter_ids",
]
