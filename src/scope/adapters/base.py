"""Shared adapter interface (Phase 4).

Every agent adapter (Cursor, Claude Code, Codex, Devin, Cline, Gemini CLI,
Antigravity CLI, Copilot, Kiro) exposes the same surface:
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
    DEVIN = "devin"
    CLINE = "cline"
    GEMINI_CLI = "gemini_cli"
    ANTIGRAVITY = "antigravity"
    COPILOT = "copilot"
    KIRO = "kiro"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


ADAPTER_CLI_NAMES: dict[str, AdapterId] = {
    "cursor": AdapterId.CURSOR,
    "claude": AdapterId.CLAUDE_CODE,
    "claude-code": AdapterId.CLAUDE_CODE,
    "claude_code": AdapterId.CLAUDE_CODE,
    "codex": AdapterId.CODEX,
    "devin": AdapterId.DEVIN,
    "cline": AdapterId.CLINE,
    "gemini": AdapterId.GEMINI_CLI,
    "gemini-cli": AdapterId.GEMINI_CLI,
    "gemini_cli": AdapterId.GEMINI_CLI,
    "antigravity": AdapterId.ANTIGRAVITY,
    "agy": AdapterId.ANTIGRAVITY,
    "antigravity-cli": AdapterId.ANTIGRAVITY,
    "copilot": AdapterId.COPILOT,
    "github-copilot": AdapterId.COPILOT,
    "kiro": AdapterId.KIRO,
}

ADAPTER_DISPLAY_NAMES: dict[AdapterId, str] = {
    AdapterId.CURSOR: "Cursor",
    AdapterId.CLAUDE_CODE: "Claude Code",
    AdapterId.CODEX: "Codex",
    AdapterId.DEVIN: "Devin Local",
    AdapterId.CLINE: "Cline",
    AdapterId.GEMINI_CLI: "Gemini CLI",
    AdapterId.ANTIGRAVITY: "Antigravity CLI",
    AdapterId.COPILOT: "GitHub Copilot",
    AdapterId.KIRO: "Kiro",
}

# Longest display name today — keep init Installed/Summary columns aligned.
ADAPTER_NAME_COL = max(len(n) for n in ADAPTER_DISPLAY_NAMES.values())


def parse_adapter_id(raw: str) -> AdapterId:
    key = raw.strip().lower().replace(" ", "-")
    if key not in ADAPTER_CLI_NAMES:
        raise ValueError(
            f"unknown adapter {raw!r}; expected cursor | claude-code | codex | "
            "devin | cline | gemini | antigravity | copilot | kiro | all"
        )
    return ADAPTER_CLI_NAMES[key]


def parse_adapter_ids(raw: str) -> list[AdapterId]:
    """Parse one adapter or `all` (every shipped adapter)."""
    key = raw.strip().lower().replace(" ", "-")
    if key == "all":
        return list(AdapterId)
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
