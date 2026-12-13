"""Cursor permission hook — deterministic policy + wrap-mode require scope run.

No LLM. Does not emit permission=ask (D015).
D017/D023: when SCOPE_WRAP=1, deny shell unless already `scope run -w <workspace> -- …`
(Cursor 3.30.14 ignores updatedCommand).
D027: never treat HOME / / / protected dirs as a workspace; no wrap hint in that case.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Any

# Ensure installed package or src layout is importable when Cursor spawns the hook.
_HERE = Path(__file__).resolve()
for candidate in (_HERE.parents[3], _HERE.parents[2], *_HERE.parents[:4]):
    if (candidate / "scope").is_dir() or (candidate / "scope" / "__init__.py").is_file():
        sys.path.insert(0, str(candidate))
        break


def _redacted_workspace_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Key names + workspace_roots/cwd values only (for diagnosing Cursor payloads)."""
    keys = sorted(str(k) for k in payload)
    out: dict[str, Any] = {"payload_keys": keys}
    for key in ("workspace_roots", "workspaceRoots", "workspace_root", "workspaceRoot"):
        if key in payload:
            out[key] = payload.get(key)
    for key in ("cwd", "CWD"):
        if key in payload:
            out[key] = payload.get(key)
    return out


_MAX_STDIN_BYTES = 1_000_000


def _log_decision(
    payload: dict[str, Any],
    result: dict[str, Any],
    *,
    profile_name: str,
    workspace_source: str | None = None,
) -> None:
    try:
        from scope.activity.recorder import ActivityRecorder
        from scope.config.paths import scope_paths
        from scope.core.models import EvidenceKind

        paths = scope_paths()
        kwargs: dict[str, Any] = {
            "adapter": "cursor",
            "profile": profile_name,
            "permission": result.get("permission"),
            "rule_id": result.get("rule_id") or payload.get("rule_id"),
            "reason": result.get("reason")
            or result.get("user_message")
            or result.get("agent_message")
            or "",
            "command": str(payload.get("command") or "")[:500],
            "path": str(payload.get("file_path") or payload.get("path") or "")[:500],
            "wrap": bool(result.get("updatedCommand"))
            or result.get("rule_id") == "shell.require_scope_run",
            "cursor_workspace_fields": _redacted_workspace_fields(payload),
        }
        if result.get("rule_name"):
            kwargs["rule_name"] = result.get("rule_name")
        if workspace_source:
            kwargs["workspace_source"] = workspace_source
        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "policy_decision",
            evidence=EvidenceKind.INFERRED,
            **kwargs,
        )
    except Exception:  # noqa: BLE001
        pass


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    from scope.adapters.policy_hook import evaluate_policy_payload

    result = evaluate_policy_payload(payload)
    profile_name = str(result.pop("_profile_name", None) or "unknown")
    ws_source = result.pop("_workspace_source", None)
    _log_decision(
        payload,
        result,
        profile_name=profile_name,
        workspace_source=str(ws_source) if ws_source else None,
    )
    return result


def main() -> int:
    """Fail closed: on unexpected errors, deny."""
    payload: dict[str, Any] = {}
    try:
        raw = sys.stdin.read(_MAX_STDIN_BYTES + 1)
        if len(raw) > _MAX_STDIN_BYTES:
            raise ValueError("stdin exceeds size limit")
        if not raw.strip():
            raise ValueError("empty stdin")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("hook payload must be a JSON object")
        payload = parsed
        result = evaluate(payload)
    except Exception as exc:  # noqa: BLE001
        result = {
            "permission": "deny",
            "user_message": f"Scope: hook failed closed ({type(exc).__name__})",
            "agent_message": "Scope policy hook error; denying for safety.",
            "rule_id": "hook.fail_closed",
            "reason": f"hook failed closed ({type(exc).__name__})",
        }
        try:
            print(traceback.format_exc(), file=sys.stderr)
        except OSError:
            pass
        try:
            _log_decision(payload, result, profile_name="unknown")
        except Exception:  # noqa: BLE001
            pass
    try:
        # afterFileEdit / afterTabFileEdit: no permission output fields (Cursor docs).
        # Side effects (revert/alert) already ran; always exit 0 with empty object.
        if result.get("_after_edit_wire") == "side_effect_only":
            json.dump({}, sys.stdout)
            sys.stdout.write("\n")
            return 0
        cursor_out = {
            k: v
            for k, v in result.items()
            if k in {"permission", "user_message", "agent_message", "updatedCommand"}
        }
        json.dump(cursor_out, sys.stdout)
        sys.stdout.write("\n")
    except OSError:
        return 2
    return 2 if result.get("permission") == "deny" else 0


if __name__ == "__main__":
    raise SystemExit(main())
