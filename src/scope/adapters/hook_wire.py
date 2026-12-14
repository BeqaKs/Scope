"""Provider hook wire formats — never loosen native permission flows.

Claude Code / Codex: an explicit PreToolUse permissionDecision "allow" can skip
provider ask prompts (D031). Scope therefore emits deny (or explicit ask) only;
policy allow → exit 0 with empty stdout (no decision / normal provider flow).

Cursor: beforeShellExecution requires schema-valid JSON on exit 0 (empty/invalid
JSON can block under failClosed). Community evidence: hook "allow" does not
bypass Cursor's own allowlist/approval — only "deny" is reliably enforced.
Scope keeps emitting permission=allow for Cursor.

Devin / Gemini CLI / Antigravity CLI / Copilot / Kiro: allow → empty stdout,
exit 0 (provider permission flow still applies). Kiro adds stdout to the agent context on exit 0,
so it must stay empty. Cline has no "no decision": allow → {"cancel": false}.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

WireResult = tuple[str, int]


def claude_or_codex_wire(result: dict[str, Any]) -> tuple[str, int]:
    """Return (stdout, exit_code) for Claude Code / Codex PreToolUse.

    - deny → JSON permissionDecision=deny, exit 2
    - ask  → JSON permissionDecision=ask, exit 0 (only when policy explicitly asks)
    - allow / other → empty stdout, exit 0 (passthrough; never emit allow)
    """
    permission = str(result.get("permission") or "deny")
    reason = (
        str(result.get("agent_message") or "")
        or str(result.get("user_message") or "")
        or str(result.get("reason") or "")
        or "Scope policy"
    )

    if permission == "deny":
        payload = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
        return json.dumps(payload, ensure_ascii=False) + "\n", 2

    if permission == "ask":
        # Escalation only when a profile explicitly requests it (D015: unused today).
        payload = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": reason,
            }
        }
        return json.dumps(payload, ensure_ascii=False) + "\n", 0

    # allow → no decision; provider's own allow/ask/deny rules still apply.
    return "", 0


def wire_has_permission_decision(stdout: str) -> bool:
    """True when stdout JSON includes hookSpecificOutput.permissionDecision."""
    text = (stdout or "").strip()
    if not text:
        return False
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        return False
    if not isinstance(doc, dict):
        return False
    specific = doc.get("hookSpecificOutput")
    if not isinstance(specific, dict):
        return False
    return "permissionDecision" in specific


def result_reason(result: dict[str, Any]) -> str:
    return (
        str(result.get("agent_message") or "")
        or str(result.get("user_message") or "")
        or str(result.get("reason") or "")
        or "Scope policy"
    )


def _is_deny(result: dict[str, Any]) -> bool:
    return str(result.get("permission") or "deny") == "deny"


def devin_wire(result: dict[str, Any]) -> WireResult:
    """Devin Local PreToolUse: exit 2 blocks; JSON ``decision: block`` mirrors it."""
    if _is_deny(result):
        payload = {"decision": "block", "reason": result_reason(result)}
        return json.dumps(payload, ensure_ascii=False) + "\n", 2
    return "", 0


def cline_wire(result: dict[str, Any]) -> WireResult:
    """Cline PreToolUse: JSON ``cancel`` on exit 0 (never a bare empty answer)."""
    if _is_deny(result):
        payload = {"cancel": True, "errorMessage": result_reason(result)}
        return json.dumps(payload, ensure_ascii=False) + "\n", 0
    return json.dumps({"cancel": False}) + "\n", 0


def gemini_wire(result: dict[str, Any]) -> WireResult:
    """Gemini CLI BeforeTool: JSON ``decision: deny`` on exit 0 (documented preference)."""
    if _is_deny(result):
        payload = {"decision": "deny", "reason": result_reason(result)}
        return json.dumps(payload, ensure_ascii=False) + "\n", 0
    return "", 0


def antigravity_wire(result: dict[str, Any]) -> WireResult:
    """Antigravity PreToolUse: exit 0 + ``decision: deny`` (user hooks fail open otherwise)."""
    return gemini_wire(result)


def copilot_wire(result: dict[str, Any]) -> WireResult:
    """Copilot preToolUse: exit 2 always denies; JSON carries the reason."""
    if _is_deny(result):
        payload = {
            "permissionDecision": "deny",
            "permissionDecisionReason": result_reason(result),
        }
        return json.dumps(payload, ensure_ascii=False) + "\n", 2
    return "", 0


def kiro_wire(result: dict[str, Any]) -> WireResult:
    """Kiro PreToolUse: non-zero exit blocks; stderr (not stdout) carries the reason."""
    if _is_deny(result):
        return "", 2
    return "", 0


WIRE_BY_ADAPTER: dict[str, Callable[[dict[str, Any]], WireResult]] = {
    "claude_code": claude_or_codex_wire,
    "codex": claude_or_codex_wire,
    "devin": devin_wire,
    "cline": cline_wire,
    "gemini_cli": gemini_wire,
    "antigravity": antigravity_wire,
    "copilot": copilot_wire,
    "kiro": kiro_wire,
}

_ADAPTER_ALIASES = {
    "claude": "claude_code",
    "claude-code": "claude_code",
    "gemini": "gemini_cli",
    "gemini-cli": "gemini_cli",
    "agy": "antigravity",
    "antigravity-cli": "antigravity",
    "github-copilot": "copilot",
}


def canonical_adapter(name: str) -> str:
    key = (name or "cursor").strip().lower()
    return _ADAPTER_ALIASES.get(key, key)


def wire_for_adapter(adapter: str, result: dict[str, Any]) -> WireResult | None:
    """Wire for non-Cursor adapters; None means the caller uses the Cursor shape."""
    wire = WIRE_BY_ADAPTER.get(canonical_adapter(adapter))
    return wire(result) if wire else None
