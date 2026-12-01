"""Shared models for policy decisions and activity evidence."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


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


class Action(BaseModel):
    kind: ActionKind
    command: str | None = None
    path: str | None = None
    workspace: Path
    home: Path
    extra: dict[str, Any] = Field(default_factory=dict)


class Decision(BaseModel):
    effect: Effect
    reason: str
    rule_id: str
    evidence: EvidenceKind = EvidenceKind.INFERRED
    # Cursor hook permission field (allow|deny only until ask is verified)
    permission: str = "allow"

    def as_hook_response(self) -> dict[str, str]:
        if self.effect == Effect.DENY:
            return {
                "permission": "deny",
                "user_message": f"Scope: {self.reason}",
                "agent_message": f"Blocked by Scope policy ({self.rule_id}): {self.reason}",
            }
        return {"permission": "allow"}
