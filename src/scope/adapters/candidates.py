"""Candidate agent adapters with official hook docs — detect only until wired.

Shipped install/apply remains Cursor / Claude Code / Codex (see registry.py).
Candidates below have vendor-documented pre-tool hooks; Scope does not yet
merge their configs. Plugin-only agents stay design-only in docs/AGENTS_SUPPORT.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from scope.config.paths import ScopePaths


class SupportStatus(str, Enum):
    SHIPPED = "shipped"
    DOCUMENTED_PENDING_WIRE = "documented_pending_wire"
    DESIGN_ONLY_PLUGIN = "design_only_plugin"
    UNSUPPORTED = "unsupported"

    def __str__(self) -> str:  # pragma: no cover
        return self.value


@dataclass(frozen=True)
class CandidateSpec:
    id: str
    display_name: str
    doc_url: str
    status: SupportStatus
    mechanism: str
    # Relative to HOME — presence implies the agent was installed at least once.
    home_markers: tuple[str, ...]
    notes: str = ""


# File/command-hook style — eligible for a future Scope merge module.
FILE_HOOK_CANDIDATES: tuple[CandidateSpec, ...] = (
    CandidateSpec(
        id="devin",
        display_name="Devin Local (Windsurf)",
        doc_url="https://docs.devin.ai/cli/extensibility/hooks/overview",
        status=SupportStatus.DOCUMENTED_PENDING_WIRE,
        mechanism=".devin/hooks.v1.json PreToolUse (block / rewrite)",
        home_markers=(".devin", ".windsurf"),
        notes="Windsurf Cascade hooks rebranded; use Devin Local docs as source of truth.",
    ),
    CandidateSpec(
        id="cline",
        display_name="Cline",
        doc_url="https://docs.cline.bot/customization/clineignore",
        status=SupportStatus.DOCUMENTED_PENDING_WIRE,
        mechanism="PreToolUse scripts under .clinerules/hooks/ or .cline/hooks/",
        home_markers=(".cline", ".clinerules"),
        notes="Also SDK plugin beforeTool: https://docs.cline.bot/sdk/plugins",
    ),
    CandidateSpec(
        id="gemini_cli",
        display_name="Gemini CLI",
        doc_url="https://geminicli.com/docs/hooks/",
        status=SupportStatus.DOCUMENTED_PENDING_WIRE,
        mechanism="settings.json hooks.BeforeTool (deny / rewrite / exit 2)",
        home_markers=(".gemini",),
    ),
    CandidateSpec(
        id="copilot",
        display_name="GitHub Copilot (CLI / cloud agent)",
        doc_url="https://docs.github.com/en/copilot/reference/hooks-reference",
        status=SupportStatus.DOCUMENTED_PENDING_WIRE,
        mechanism="preToolUse hooks in .github/hooks/*.json or ~/.copilot/hooks/",
        home_markers=(".copilot",),
        notes="VS Code agent hooks are a separate preview surface.",
    ),
    CandidateSpec(
        id="kiro",
        display_name="Kiro",
        doc_url="https://kiro.dev/docs/hooks/",
        status=SupportStatus.DOCUMENTED_PENDING_WIRE,
        mechanism=".kiro/hooks/*.json PreToolUse / PermissionRequest",
        home_markers=(".kiro",),
    ),
)

# In-process plugin APIs — need a different packaging model than shell hooks.
PLUGIN_ONLY_CANDIDATES: tuple[CandidateSpec, ...] = (
    CandidateSpec(
        id="openclaw",
        display_name="OpenClaw",
        doc_url="https://docs.openclaw.ai/plugins/hooks/tool-policy",
        status=SupportStatus.DESIGN_ONLY_PLUGIN,
        mechanism='api.on("before_tool_call") plugin hook',
        home_markers=(),
    ),
    CandidateSpec(
        id="opencode",
        display_name="OpenCode",
        doc_url="https://opencode.ai/docs/build/plugins/server/",
        status=SupportStatus.DESIGN_ONLY_PLUGIN,
        mechanism='ctx.tool.hook("execute.before")',
        home_markers=(".opencode",),
    ),
    CandidateSpec(
        id="amp",
        display_name="Amp",
        doc_url="https://ampcode.com/docs/customize/plugins",
        status=SupportStatus.DESIGN_ONLY_PLUGIN,
        mechanism='amp.on("tool.call") allow/reject/modify/synthesize',
        home_markers=(),
    ),
)

UNSUPPORTED: tuple[CandidateSpec, ...] = (
    CandidateSpec(
        id="roo_code",
        display_name="Roo Code",
        doc_url="https://roocodeinc.github.io/Roo-Code/",
        status=SupportStatus.UNSUPPORTED,
        mechanism="none (no official hooks docs; product sunset)",
        home_markers=(),
    ),
)


def all_candidates() -> tuple[CandidateSpec, ...]:
    return FILE_HOOK_CANDIDATES + PLUGIN_ONLY_CANDIDATES + UNSUPPORTED


def detect_candidate(paths: ScopePaths, spec: CandidateSpec) -> bool:
    home = Path(paths.home)
    return any((home / marker).exists() for marker in spec.home_markers)


def detect_file_hook_candidates(paths: ScopePaths) -> list[tuple[CandidateSpec, bool]]:
    return [(spec, detect_candidate(paths, spec)) for spec in FILE_HOOK_CANDIDATES]
