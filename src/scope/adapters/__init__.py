"""Agent adapters — Cursor, Claude Code, Codex (shared AgentAdapter protocol)."""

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
    "parse_adapter_id",
    "parse_adapter_ids",
]
