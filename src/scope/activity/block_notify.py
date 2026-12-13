"""Coalesce high/severe block alerts into one persistent notification (D088).

ScopeBar mirrors this state machine in Swift (``BlockAlertCoalescer``). Activity
logging stays one-line-per-block; only the user-facing alert is coalesced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

# Keep in sync with macos/ScopeBar/.../BlockAlertCoalescer.swift
STABLE_NOTIFICATION_ID = "com.beqaks.scope.guard.blocked"
DEDUPE_WINDOW_SECONDS = 3.0
# osascript cannot replace banners; throttle identical fallback posts.
FALLBACK_REPOST_SECONDS = 30.0
DETAIL_MAX = 80

_AGENT_NAMES = {
    "cursor": "Cursor",
    "claude": "Claude Code",
    "claude_code": "Claude Code",
    "claude-code": "Claude Code",
    "codex": "Codex",
    "copilot": "Copilot",
    "github_copilot": "Copilot",
}


def agent_display_name(adapter: str | None) -> str:
    key = (adapter or "").strip().lower()
    if not key:
        return "Unknown agent"
    return _AGENT_NAMES.get(key) or key.replace("_", " ").title()


def truncate_detail(text: str, limit: int = DETAIL_MAX) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3] + "..."


@dataclass(frozen=True)
class BlockFingerprint:
    adapter: str
    rule_id: str
    detail: str


@dataclass
class CoalesceState:
    count: int = 0
    latest_adapter: str = ""
    latest_detail: str = ""
    latest_rule_id: str = ""
    latest_severity: str = "high"
    last_fingerprint: BlockFingerprint | None = None
    last_fingerprint_at: float | None = None
    last_fallback_at: float | None = None
    last_fallback_kind: str | None = None


class DecisionKind(str, Enum):
    IGNORE = "ignore"
    DEDUPED = "deduped"
    POST = "post"


@dataclass(frozen=True)
class BlockNotifyDecision:
    kind: DecisionKind
    state: CoalesceState
    title: str = ""
    body: str = ""
    sound: bool = False
    """True when osascript fallback should show a banner (UN always replaces)."""
    fallback_banner: bool = False


@dataclass
class BlockNotifyCoalescer:
    """Pure coalescer: identical fingerprints within ``dedupe_window`` do not bump count."""

    dedupe_window: float = DEDUPE_WINDOW_SECONDS
    fallback_repost: float = FALLBACK_REPOST_SECONDS
    state: CoalesceState = field(default_factory=CoalesceState)

    def acknowledge(self) -> CoalesceState:
        self.state = CoalesceState()
        return self.state

    def consider(
        self,
        *,
        adapter: str | None,
        rule_id: str | None,
        command: str | None = None,
        path: str | None = None,
        reason: str | None = None,
        severity: str | None,
        now: float,
        paused: bool = False,
    ) -> BlockNotifyDecision:
        if paused:
            return BlockNotifyDecision(DecisionKind.IGNORE, self.state)
        sev = (severity or "").strip().lower()
        if sev not in {"high", "severe"}:
            return BlockNotifyDecision(DecisionKind.IGNORE, self.state)

        adapter_key = (adapter or "unknown").strip().lower() or "unknown"
        rule = (rule_id or "").strip()
        detail_raw = (command or path or reason or rule or "blocked action").strip()
        detail = truncate_detail(detail_raw)
        fp = BlockFingerprint(adapter=adapter_key, rule_id=rule, detail=detail)

        st = self.state
        if (
            st.last_fingerprint == fp
            and st.last_fingerprint_at is not None
            and (now - st.last_fingerprint_at) < self.dedupe_window
        ):
            st.last_fingerprint_at = now
            return BlockNotifyDecision(DecisionKind.DEDUPED, st)

        st.count += 1
        st.latest_adapter = adapter_key
        st.latest_detail = detail
        st.latest_rule_id = rule
        st.latest_severity = sev
        st.last_fingerprint = fp
        st.last_fingerprint_at = now

        title, body = format_coalesced_message(
            count=st.count,
            detail=detail,
            adapter=adapter_key,
            severity=sev,
        )
        kind_key = f"{adapter_key}:{rule}"
        fallback = _should_fallback_banner(
            state=st,
            kind_key=kind_key,
            now=now,
            repost_after=self.fallback_repost,
        )
        if fallback:
            st.last_fallback_at = now
            st.last_fallback_kind = kind_key

        return BlockNotifyDecision(
            kind=DecisionKind.POST,
            state=st,
            title=title,
            body=body,
            sound=sev == "severe",
            fallback_banner=fallback,
        )


def format_coalesced_message(
    *,
    count: int,
    detail: str,
    adapter: str,
    severity: str,
) -> tuple[str, str]:
    noun = "action" if count == 1 else "actions"
    agent = agent_display_name(adapter)
    title = "Scope Guard — severe" if severity == "severe" else "Scope Guard"
    body = f"Scope blocked {count} {noun}; latest: {detail} ({agent})"
    return title, body


def _should_fallback_banner(
    *,
    state: CoalesceState,
    kind_key: str,
    now: float,
    repost_after: float,
) -> bool:
    if state.last_fallback_at is None:
        return True
    if state.last_fallback_kind != kind_key:
        return True
    return (now - state.last_fallback_at) >= repost_after
