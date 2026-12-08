"""Agent adapters — Cursor, Claude Code, Codex, Devin, Cline, Gemini CLI, Copilot, Kiro.

Heavy registry/adapters load lazily so ``python -m scope.adapters.hook_runner``
and ``scope --help`` stay lean.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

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

if TYPE_CHECKING:
    from scope.adapters.registry import get_adapter as get_adapter
    from scope.adapters.registry import list_adapters as list_adapters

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


def __getattr__(name: str) -> Any:
    if name in {"get_adapter", "list_adapters", "shipped_ids", "file_hook_specs"}:
        from scope.adapters import registry

        return getattr(registry, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
