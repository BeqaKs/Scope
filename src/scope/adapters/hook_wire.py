"""Provider hook wire formats — never loosen native permission flows.

Claude Code / Codex: an explicit PreToolUse permissionDecision "allow" can skip
provider ask prompts (D031). Scope therefore emits deny (or explicit ask) only;
policy allow → exit 0 with empty stdout (no decision / normal provider flow).

Cursor: beforeShellExecution requires schema-valid JSON on exit 0 (empty/invalid
JSON can block under failClosed). Community evidence: hook "allow" does not
bypass Cursor's own allowlist/approval — only "deny" is reliably enforced.
Scope keeps emitting permission=allow for Cursor.
"""

from __future__ import annotations

import json
from typing import Any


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
