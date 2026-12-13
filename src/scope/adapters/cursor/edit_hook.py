"""Cursor afterFileEdit / afterTabFileEdit — inspect, alert, best-effort revert.

Cursor has no pre-write hook for arbitrary IDE buffers (D081/D087). Agent
``Write`` tools can be denied via ``preToolUse``. ``afterFileEdit`` /
``afterTabFileEdit`` fire after the change with ``edits[{old_string,new_string}]``
but cannot block; Scope scans the payload, denies in activity, and reverts on
disk when policy would have blocked. Missing or unusable edit payloads fail
safe with a high-severity alert (cannot claim the content was inspected).
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scope.core.lookalikes import normalize_for_match
from scope.core.models import Action, ActionKind, Decision, Effect, EvidenceKind
from scope.core.policy import (
    DESTRUCTIVE_RE,
    OBFUSCATED_EXEC_RE,
    SENSITIVE_PATH_COMPONENT_RE,
    SENSITIVE_SHELL_RE,
    TAMPER_SHELL_RE,
    decide,
)

_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"
)
_SHEBANG_RE = re.compile(r"^#!\s*/", re.MULTILINE)

EDIT_EVENTS = frozenset({"afterFileEdit", "afterTabFileEdit"})


def is_edit_event(event: str) -> bool:
    return event in EDIT_EVENTS


def extract_edits(payload: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Return the edits list, or None when the payload is unusable for inspection."""
    raw = payload.get("edits")
    if raw is None:
        return None
    if not isinstance(raw, list):
        return None
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        out.append(item)
    return out


def joined_new_content(edits: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for edit in edits:
        new = edit.get("new_string")
        if isinstance(new, str) and new:
            parts.append(new)
        line = edit.get("new_line")
        if isinstance(line, str) and line:
            parts.append(line)
    return "\n".join(parts)


def scan_edit_content(content: str) -> Decision | None:
    """Deny when proposed edit text itself carries high-risk payloads."""
    if not content:
        return None
    folded = normalize_for_match(content)
    if _PRIVATE_KEY_RE.search(content) or _PRIVATE_KEY_RE.search(folded):
        return Decision(
            effect=Effect.DENY,
            reason="private key material in edit content",
            rule_id="fs.edit_secret_content",
            evidence=EvidenceKind.INFERRED,
            permission="deny",
        )
    if TAMPER_SHELL_RE.search(folded) or TAMPER_SHELL_RE.search(content):
        return Decision(
            effect=Effect.DENY,
            reason="Scope/hook tamper intent in edit content",
            rule_id="fs.edit_tamper_content",
            evidence=EvidenceKind.INFERRED,
            permission="deny",
        )
    shellish = bool(_SHEBANG_RE.search(content)) or any(
        token in content for token in ("#!/bin/", "bash -c", "curl ", "wget ")
    )
    if shellish:
        if DESTRUCTIVE_RE.search(content) or DESTRUCTIVE_RE.search(folded):
            return Decision(
                effect=Effect.DENY,
                reason="destructive shell pattern in edit content",
                rule_id="fs.edit_destructive_content",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
        if OBFUSCATED_EXEC_RE.search(content) or OBFUSCATED_EXEC_RE.search(folded):
            return Decision(
                effect=Effect.DENY,
                reason="obfuscated exec pattern in edit content",
                rule_id="fs.edit_obfuscated_content",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
        if SENSITIVE_SHELL_RE.search(folded) or SENSITIVE_PATH_COMPONENT_RE.search(
            folded
        ):
            return Decision(
                effect=Effect.DENY,
                reason="sensitive path intent in edit content",
                rule_id="fs.edit_sensitive_content",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
    return None


def decide_edit_payload(
    payload: dict[str, Any],
    *,
    profile: Any,
    home: Path,
    workspace: Path,
) -> tuple[Decision, list[dict[str, Any]] | None]:
    """Path + content policy for an after*FileEdit payload.

    Returns ``(decision, edits)``. ``edits is None`` means the payload could not
    be inspected (fail-safe caller must alert).
    """
    file_path = str(payload.get("file_path") or payload.get("path") or "")
    edits = extract_edits(payload)
    action = Action(
        kind=ActionKind.WRITE_FILE,
        path=file_path or None,
        workspace=workspace,
        home=home,
    )
    path_decision = decide(action, profile)
    if edits is None:
        # Uninspectable: if path policy already denies, keep that; otherwise
        # fail closed on content we cannot see.
        if path_decision.effect == Effect.DENY:
            return path_decision, None
        return (
            Decision(
                effect=Effect.DENY,
                reason="afterFileEdit payload missing usable edits; cannot inspect content",
                rule_id="hook.edit_uninspectable",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            ),
            None,
        )

    if path_decision.effect == Effect.DENY:
        return path_decision, edits

    content_hit = scan_edit_content(joined_new_content(edits))
    if content_hit is not None:
        return content_hit, edits
    return path_decision, edits


def _is_create_only(edits: list[dict[str, Any]]) -> bool:
    return bool(edits) and all(
        isinstance(e.get("old_string"), str)
        and e.get("old_string") == ""
        and isinstance(e.get("new_string"), str)
        and bool(e.get("new_string"))
        for e in edits
    )


def revert_edits(file_path: Path, edits: list[dict[str, Any]]) -> bool:
    """Best-effort reverse of Cursor edit hunks on disk. Returns True on write."""
    if not edits:
        return False
    try:
        # Pure create hunks: remove the file when its body matches the new text.
        if _is_create_only(edits):
            if not file_path.exists():
                return False
            if file_path.is_file():
                body = file_path.read_text(encoding="utf-8")
                expected = "".join(
                    str(e.get("new_string") or "") for e in edits
                )
                if body == expected or body == expected.rstrip("\n") or expected in body:
                    file_path.unlink()
                    return True
            return False

        if not file_path.is_file():
            return False
        text = file_path.read_text(encoding="utf-8")
    except OSError:
        return False

    updated = text
    for edit in reversed(edits):
        old = edit.get("old_string")
        new = edit.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str):
            continue
        if new and new in updated:
            updated = updated.replace(new, old, 1)
        elif not new and old:
            # Deletion hunk — re-insert is ambiguous without range; skip.
            continue
    if updated == text:
        return False
    try:
        file_path.write_text(updated, encoding="utf-8")
        return True
    except OSError:
        return False


def raise_edit_alert(
    *,
    rule_id: str,
    reason: str,
    file_path: str,
    reverted: bool,
    adapter: str = "cursor",
) -> Path | None:
    """High-severity flag + activity when an after-edit was blocked post-facto."""
    try:
        from scope.config.paths import scope_paths
        from scope.hardening.alerts import alerts_dir
        from scope.hardening.permissions import ensure_private_file
    except Exception:  # noqa: BLE001
        return None

    paths = scope_paths()
    if not paths.scope_home.is_dir():
        return None
    try:
        alerts_dir(paths).mkdir(mode=0o700, parents=True, exist_ok=True)
        alerts_dir(paths).chmod(0o700)
    except OSError:
        return None

    ts = datetime.now(UTC).isoformat()
    flag = alerts_dir(paths) / "cursor_edit_blocked"
    detail = {
        "rule_id": rule_id,
        "raised_at": ts,
        "adapter": adapter,
        "path": file_path[:500],
        "reverted": reverted,
        "detail": reason,
    }
    try:
        ensure_private_file(flag, json.dumps(detail, indent=2) + "\n")
    except OSError:
        return None

    try:
        from scope.activity.recorder import ActivityRecorder
        from scope.core.models import EvidenceKind

        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "protection_alert",
            evidence=EvidenceKind.OBSERVED,
            adapter=adapter,
            permission="deny",
            rule_id=rule_id,
            reason=reason,
            path=file_path[:500],
            severity="high",
            severity_reason=rule_id,
            reverted=reverted,
        )
    except Exception:  # noqa: BLE001
        pass
    return flag


def handle_after_edit(
    payload: dict[str, Any],
    *,
    profile: Any,
    home: Path,
    workspace: Path,
) -> dict[str, Any]:
    """Inspect after*FileEdit, revert + alert on deny; wire response is always empty."""
    decision, edits = decide_edit_payload(
        payload, profile=profile, home=home, workspace=workspace
    )
    file_path = str(payload.get("file_path") or payload.get("path") or "")
    reverted = False
    if decision.effect == Effect.DENY:
        if edits is not None and file_path:
            reverted = revert_edits(Path(file_path), edits)
        raise_edit_alert(
            rule_id=decision.rule_id,
            reason=decision.reason,
            file_path=file_path,
            reverted=reverted,
        )
    # afterFileEdit / afterTabFileEdit have no permission output fields.
    return {
        "permission": "allow" if decision.effect == Effect.ALLOW else "deny",
        "rule_id": decision.rule_id,
        "reason": decision.reason,
        "reverted": reverted,
        "_after_edit_wire": "side_effect_only",
        "_profile_name": (
            profile.name.value if hasattr(profile.name, "value") else str(profile.name)
        ),
    }
