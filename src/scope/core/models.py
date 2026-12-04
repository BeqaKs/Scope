"""Shared models for policy decisions and activity evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class EvidenceKind(str, Enum):
    OBSERVED = "observed"
    INFERRED = "inferred"


class ActionKind(str, Enum):
    SHELL = "shell"
    READ_FILE = "read_file"
    WRITE_FILE = "write_file"
    NETWORK = "network"
    OTHER = "other"


class Effect(str, Enum):
    ALLOW = "allow"
    DENY = "deny"


@dataclass
class Action:
    kind: ActionKind
    workspace: Path
    home: Path
    command: str | None = None
    path: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.kind, str):
            self.kind = ActionKind(self.kind)
        self.workspace = Path(self.workspace)
        self.home = Path(self.home)


@dataclass
class Decision:
    effect: Effect
    reason: str
    rule_id: str
    evidence: EvidenceKind = EvidenceKind.INFERRED
    # Cursor hook permission field (allow|deny only until ask is verified)
    permission: str = "allow"
    # Optional user-facing protect rule name (custom rules / activity payload).
    rule_name: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.effect, str):
            self.effect = Effect(self.effect)
        if isinstance(self.evidence, str):
            self.evidence = EvidenceKind(self.evidence)

    def as_hook_response(self) -> dict[str, str]:
        if self.effect == Effect.DENY:
            return {
                "permission": "deny",
                "user_message": f"Scope: {self.reason}",
                "agent_message": f"Blocked by Scope policy ({self.rule_id}): {self.reason}",
            }
        return {"permission": "allow"}
