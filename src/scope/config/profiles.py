"""Autonomy profiles — small fixed set; Balanced is default."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal


class ProfileName(str, Enum):
    BALANCED = "balanced"
    AUTONOMOUS = "autonomous"
    STRICT = "strict"


@dataclass(frozen=True)
class Profile:
    name: ProfileName
    summary: str
    # Cursor sandbox.json fragment (merged; never silent full overwrite of unknowns)
    sandbox: dict[str, Any] = field(default_factory=dict)
    # Extra sensitive path markers for the Scope hook (substring match)
    sensitive_markers: list[str] = field(default_factory=list)
    # Whether hook also flags destructive shell patterns (advisory until Phase 2 OS)
    block_destructive_shell: bool = False
    # permissions.json hints (merged allowlists stay additive; empty means leave alone)
    terminal_allowlist_extra: list[str] = field(default_factory=list)
    # Stricter profiles may clear auto-broadening — documented as configured-unverified
    prefer_ask_for_unknown_shell: bool = False
    # Pre-existing hardlink aliases to protected inodes (D016): warn or refuse.
    hardlink_preflight: Literal["warn", "refuse"] = "warn"


_PROFILES: dict[ProfileName, Profile] = {
    ProfileName.BALANCED: Profile(
        name=ProfileName.BALANCED,
        summary="Normal development in the workspace; credentials and out-of-scope paths restricted.",
        sandbox={
            "type": "workspace_readwrite",
            "disableTmpWrite": False,
        },
        sensitive_markers=[
            ".ssh/",
            "id_rsa",
            "id_ed25519",
            ".aws/credentials",
            ".gnupg/",
            ".kube/config",
            ".npmrc",
            ".netrc",
        ],
        block_destructive_shell=True,
        prefer_ask_for_unknown_shell=False,
        hardlink_preflight="warn",
    ),
    ProfileName.AUTONOMOUS: Profile(
        name=ProfileName.AUTONOMOUS,
        summary="Broad freedom inside the workspace; critical credential protections remain.",
        sandbox={
            "type": "workspace_readwrite",
            "disableTmpWrite": False,
        },
        sensitive_markers=[
            ".ssh/",
            "id_rsa",
            "id_ed25519",
            ".aws/credentials",
            ".gnupg/",
        ],
        block_destructive_shell=True,
        prefer_ask_for_unknown_shell=False,
        terminal_allowlist_extra=["git", "pytest", "npm", "pnpm", "uv", "python", "pip"],
        hardlink_preflight="warn",
    ),
    ProfileName.STRICT: Profile(
        name=ProfileName.STRICT,
        summary="Aggressive limits; prefer approval for more shell; still not unrestricted.",
        sandbox={
            "type": "workspace_readwrite",
            "readBoundary": "workspace",
            "disableTmpWrite": True,
        },
        sensitive_markers=[
            ".ssh/",
            "id_rsa",
            "id_ed25519",
            ".aws/credentials",
            ".gnupg/",
            ".kube/config",
            ".npmrc",
            ".netrc",
            ".env",
            "credentials.json",
        ],
        block_destructive_shell=True,
        prefer_ask_for_unknown_shell=True,
        hardlink_preflight="refuse",
    ),
}


def get_profile(name: ProfileName | str) -> Profile:
    key = ProfileName(name) if not isinstance(name, ProfileName) else name
    return _PROFILES[key]


def list_profiles() -> list[Profile]:
    return [_PROFILES[n] for n in ProfileName]


DEFAULT_PROFILE = ProfileName.BALANCED
