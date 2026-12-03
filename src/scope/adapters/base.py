"""Shared adapter interface (Phase 4).

Every agent adapter (Cursor, Claude Code, Codex) exposes the same surface:
detect → apply/setup → status → rollback → verify hooks. Status labels stay
honest: enforced-verified only with a verification test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName
from scope.core.labels import CoverageLabel


class AdapterId(str, Enum):
    CURSOR = "cursor"
    CLAUDE_CODE = "claude_code"
    CODEX = "codex"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


ADAPTER_CLI_NAMES: dict[str, AdapterId] = {
    "cursor": AdapterId.CURSOR,
    "claude": AdapterId.CLAUDE_CODE,
    "claude-code": AdapterId.CLAUDE_CODE,
    "claude_code": AdapterId.CLAUDE_CODE,
    "codex": AdapterId.CODEX,
}

ADAPTER_DISPLAY_NAMES: dict[AdapterId, str] = {
    AdapterId.CURSOR: "Cursor",
    AdapterId.CLAUDE_CODE: "Claude Code",
    AdapterId.CODEX: "Codex",
}


def parse_adapter_id(raw: str) -> AdapterId:
    key = raw.strip().lower().replace(" ", "-")
    if key not in ADAPTER_CLI_NAMES:
        raise ValueError(
            f"unknown adapter {raw!r}; expected cursor | claude-code | codex | all"
        )
    return ADAPTER_CLI_NAMES[key]


def parse_adapter_ids(raw: str) -> list[AdapterId]:
    """Parse one adapter or `all` (Cursor + Claude Code + Codex)."""
    key = raw.strip().lower().replace(" ", "-")
    if key == "all":
        return [AdapterId.CURSOR, AdapterId.CLAUDE_CODE, AdapterId.CODEX]
    return [parse_adapter_id(raw)]


@dataclass(frozen=True)
class DetectResult:
    adapter: AdapterId
    present: bool
    config_dir: Path | None
    detail: str
    extras: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ApplyResult:
    adapter: AdapterId
    profile: ProfileName
    backup_id: str
    wrote: list[str]
    created_config_dir: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class StatusRow:
    capability: str
    agent: CoverageLabel
    hook: CoverageLabel
    os_enforced: CoverageLabel
    detail: str
    adapter: AdapterId | None = None


@dataclass(frozen=True)
class RollbackResult:
    adapter: AdapterId
    backup_id: str
    restored: list[str]
    force: bool = False
    conflicts: list[str] = field(default_factory=list)


@runtime_checkable
class AgentAdapter(Protocol):
    """Minimal contract every provider adapter must implement."""

    id: AdapterId

    def detect(self, paths: ScopePaths) -> DetectResult: ...

    def apply(
        self,
        paths: ScopePaths,
        profile: ProfileName | str,
        *,
        wrap_shell: bool | None = None,
        rebuild_runtime: bool = False,
        create_config_dir: bool = True,
        project: Path | None = None,
    ) -> ApplyResult: ...

    def status_rows(self, paths: ScopePaths) -> list[StatusRow]: ...

    def rollback(self, paths: ScopePaths, *, force: bool = False) -> RollbackResult: ...


def format_status_table(rows: list[StatusRow]) -> str:
    lines = [
        f"{'Capability':<48} {'Agent':<22} {'Hook':<22} {'OS':<22}",
        "-" * 116,
    ]
    for row in rows:
        prefix = f"[{row.adapter.value}] " if row.adapter else ""
        cap = f"{prefix}{row.capability}"
        lines.append(
            f"{cap:<48} {row.agent.value:<22} {row.hook.value:<22} {row.os_enforced.value:<22}"
        )
        if row.detail:
            lines.append(f"  detail: {row.detail}")
    return "\n".join(lines)
