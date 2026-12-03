"""Shipped AgentAdapter registry — one entry per supported agent."""

from __future__ import annotations

from scope.adapters.base import AdapterId, AgentAdapter
from scope.adapters.claude_code.adapter import ClaudeCodeAdapter
from scope.adapters.codex.adapter import CodexAdapter
from scope.adapters.cursor.adapter import CursorAdapter

_SHIPPED: dict[AdapterId, AgentAdapter] = {
    AdapterId.CURSOR: CursorAdapter(),
    AdapterId.CLAUDE_CODE: ClaudeCodeAdapter(),
    AdapterId.CODEX: CodexAdapter(),
}


def get_adapter(adapter_id: AdapterId) -> AgentAdapter:
    try:
        return _SHIPPED[adapter_id]
    except KeyError as exc:  # pragma: no cover - guarded by parse_adapter_id
        raise KeyError(f"no shipped adapter for {adapter_id}") from exc


def list_adapters() -> list[AgentAdapter]:
    return [_SHIPPED[aid] for aid in AdapterId]


def shipped_ids() -> tuple[AdapterId, ...]:
    return tuple(AdapterId)
