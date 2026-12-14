"""Shipped AgentAdapter registry — one entry per supported agent."""

from __future__ import annotations

from scope.adapters.antigravity.adapter import AntigravityAdapter
from scope.adapters.base import AdapterId, AgentAdapter
from scope.adapters.claude_code.adapter import ClaudeCodeAdapter
from scope.adapters.cline.adapter import ClineAdapter
from scope.adapters.codex.adapter import CodexAdapter
from scope.adapters.copilot.adapter import CopilotAdapter
from scope.adapters.cursor.adapter import CursorAdapter
from scope.adapters.devin.adapter import DevinAdapter
from scope.adapters.file_hook import FileHookSpec
from scope.adapters.gemini_cli.adapter import GeminiCliAdapter
from scope.adapters.kiro.adapter import KiroAdapter

_SHIPPED: dict[AdapterId, AgentAdapter] = {
    AdapterId.CURSOR: CursorAdapter(),
    AdapterId.CLAUDE_CODE: ClaudeCodeAdapter(),
    AdapterId.CODEX: CodexAdapter(),
    AdapterId.DEVIN: DevinAdapter(),
    AdapterId.CLINE: ClineAdapter(),
    AdapterId.GEMINI_CLI: GeminiCliAdapter(),
    AdapterId.ANTIGRAVITY: AntigravityAdapter(),
    AdapterId.COPILOT: CopilotAdapter(),
    AdapterId.KIRO: KiroAdapter(),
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


def file_hook_specs() -> dict[AdapterId, FileHookSpec]:
    """Install specs for the file-hook adapters (integrity / repair scan these)."""
    from scope.adapters.antigravity.apply import SPEC as ANTIGRAVITY
    from scope.adapters.cline.apply import SPEC as CLINE
    from scope.adapters.copilot.apply import SPEC as COPILOT
    from scope.adapters.devin.apply import SPEC as DEVIN
    from scope.adapters.gemini_cli.apply import SPEC as GEMINI
    from scope.adapters.kiro.apply import SPEC as KIRO

    return {
        AdapterId.DEVIN: DEVIN,
        AdapterId.CLINE: CLINE,
        AdapterId.GEMINI_CLI: GEMINI,
        AdapterId.ANTIGRAVITY: ANTIGRAVITY,
        AdapterId.COPILOT: COPILOT,
        AdapterId.KIRO: KIRO,
    }
