"""Doctor-derived protection status for the watch header (read-only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scope.config.paths import ScopePaths
from scope.core.labels import CoverageLabel
from scope.verification.doctor import DoctorCheck, run_doctor

FILE_HOOK_AGENT_KEYS = (
    "devin",
    "cline",
    "gemini_cli",
    "antigravity",
    "copilot",
    "kiro",
)


@dataclass
class AgentProtection:
    adapter: str
    status: str  # ok | inactive | missing | failed
    detail: str = ""


@dataclass
class ProtectionSnapshot:
    agents: list[AgentProtection] = field(default_factory=list)
    any_inactive: bool = False
    checks: list[DoctorCheck] = field(default_factory=list)

    def header_bits(self) -> str:
        parts: list[str] = []
        for agent in self.agents:
            glyph = {
                "ok": "✓",
                "inactive": "INACTIVE",
                "failed": "!",
                "missing": "·",
            }.get(agent.status, "?")
            parts.append(f"{agent.adapter}:{glyph}")
        return " ".join(parts)

    def as_dict(self) -> dict[str, Any]:
        return {
            "any_inactive": self.any_inactive,
            "agents": [
                {"adapter": a.adapter, "status": a.status, "detail": a.detail}
                for a in self.agents
            ],
        }


def _check_map(checks: list[DoctorCheck]) -> dict[str, DoctorCheck]:
    return {c.name: c for c in checks}


def _agent_from_checks(
    adapter: str,
    *,
    integrity_name: str,
    trust_name: str | None,
    checks: dict[str, DoctorCheck],
) -> AgentProtection:
    integrity = checks.get(integrity_name)
    if integrity is None or integrity.label == CoverageLabel.UNSUPPORTED:
        return AgentProtection(adapter, "missing", integrity.detail if integrity else "")
    if integrity.label == CoverageLabel.FAILED:
        return AgentProtection(adapter, "failed", integrity.detail)
    if trust_name:
        trust = checks.get(trust_name)
        if trust is not None and trust.label == CoverageLabel.FAILED:
            detail = trust.detail
            if "INACTIVE" not in detail.upper():
                detail = f"INACTIVE: {detail}"
            return AgentProtection(adapter, "inactive", detail)
        if trust is not None and trust.label == CoverageLabel.ENFORCED_VERIFIED:
            return AgentProtection(adapter, "ok", trust.detail)
    if integrity.label in {
        CoverageLabel.CONFIGURED_UNVERIFIED,
        CoverageLabel.ENFORCED_VERIFIED,
        CoverageLabel.ADVISORY,
    }:
        return AgentProtection(adapter, "ok", integrity.detail)
    return AgentProtection(adapter, "failed", integrity.detail)


def protection_snapshot(
    paths: ScopePaths,
    *,
    workspace=None,
    doctor=run_doctor,
) -> ProtectionSnapshot:
    checks = doctor(paths, workspace=workspace)
    by_name = _check_map(checks)
    # Always emit every shipped adapter (registry order via FILE_HOOK_AGENT_KEYS)
    # so ScopeBar / status --json cannot drift to a hardcoded three-agent subset.
    # Missing integrity checks → status "missing" (not omitted).
    agents = [
        _agent_from_checks(
            "cursor",
            integrity_name="cursor_hooks_integrity",
            trust_name=None,
            checks=by_name,
        ),
        _agent_from_checks(
            "claude",
            integrity_name="claude_hooks_integrity",
            trust_name=None,
            checks=by_name,
        ),
        _agent_from_checks(
            "codex",
            integrity_name="codex_hooks_integrity",
            trust_name="codex_hook_trust",
            checks=by_name,
        ),
    ]
    for adapter in FILE_HOOK_AGENT_KEYS:
        agents.append(
            _agent_from_checks(
                adapter,
                integrity_name=f"{adapter}_hooks_integrity",
                trust_name=None,
                checks=by_name,
            )
        )
    any_inactive = any(a.status in {"inactive", "failed"} for a in agents)
    return ProtectionSnapshot(agents=agents, any_inactive=any_inactive, checks=checks)
