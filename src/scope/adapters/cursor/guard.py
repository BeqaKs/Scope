"""Cursor permission hook — deterministic policy + wrap-mode require scope run.

No LLM. Does not emit permission=ask (D015).
D017/D023: when SCOPE_WRAP=1, deny shell unless already `scope run -w <workspace> -- …`
(Cursor 3.30.14 ignores updatedCommand).
"""

from __future__ import annotations

import json
import os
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


def _workspace_from_payload(payload: dict[str, Any]) -> Path:
    from scope.adapters.cursor.wrap_shell import collect_workspace_roots, normalize_workspace_path

    env_ws = os.environ.get("SCOPE_WORKSPACE") or os.environ.get("CURSOR_PROJECT_DIR")
    roots = collect_workspace_roots(env_ws, payload=payload)
    if env_ws:
        try:
            return normalize_workspace_path(env_ws)
        except OSError:
            return Path(env_ws).expanduser()
    if roots:
        return roots[0]
    return Path.cwd()


def _load_context(payload: dict[str, Any] | None = None) -> tuple[Any, Path, Path, list[Path]]:
    from scope.adapters.cursor.wrap_shell import collect_workspace_roots
    from scope.config.paths import scope_paths
    from scope.config.profiles import get_profile
    from scope.config.state import load_state

    paths = scope_paths()
    state = load_state(paths)
    profile_name = os.environ.get("SCOPE_PROFILE") or (state.profile.value if state else "balanced")
    profile = get_profile(profile_name)
    home = paths.home
    payload = payload or {}
    workspace = _workspace_from_payload(payload)
    roots = collect_workspace_roots(
        workspace,
        os.environ.get("SCOPE_WORKSPACE"),
        os.environ.get("CURSOR_PROJECT_DIR"),
        payload=payload,
    )
    return profile, home, workspace, roots


_MAX_STDIN_BYTES = 1_000_000

_KNOWN_EVENTS = frozenset(
    {
        "",
        "beforeShellExecution",
        "beforeReadFile",
        "afterFileEdit",
        "beforeSubmitPrompt",
        "sessionStart",
        "preToolUse",
        "postToolUse",
    }
)


def _log_decision(payload: dict[str, Any], result: dict[str, Any], *, profile_name: str) -> None:
    try:
        from scope.activity.recorder import ActivityRecorder
        from scope.config.paths import scope_paths
        from scope.core.models import EvidenceKind

        paths = scope_paths()
        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "policy_decision",
            evidence=EvidenceKind.INFERRED,
            profile=profile_name,
            permission=result.get("permission"),
            rule_id=result.get("rule_id") or payload.get("rule_id"),
            reason=result.get("reason")
            or result.get("user_message")
            or result.get("agent_message")
            or "",
            command=str(payload.get("command") or "")[:500],
            path=str(payload.get("file_path") or payload.get("path") or "")[:500],
            wrap=bool(result.get("updatedCommand"))
            or result.get("rule_id") == "shell.require_scope_run",
        )
    except Exception:  # noqa: BLE001
        pass


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    from scope.adapters.cursor.wrap_shell import (
        require_scope_run_decision,
        wrap_enabled_from_env,
    )
    from scope.core.models import Action, ActionKind, Effect
    from scope.core.policy import decide

    event = str(payload.get("hook_event_name") or payload.get("event") or "")
    if event and event not in _KNOWN_EVENTS:
        result = {
            "permission": "deny",
            "user_message": f"Scope: unknown hook event ({event})",
            "agent_message": "Scope fail-closed: unrecognized hook event.",
            "rule_id": "hook.unknown_event",
            "reason": f"unknown hook event ({event})",
        }
        try:
            profile, _, _, _ = _load_context(payload)
            pname = profile.name.value
        except Exception:  # noqa: BLE001
            pname = "unknown"
        _log_decision(payload, result, profile_name=pname)
        return result

    profile, home, workspace, roots = _load_context(payload)
    command = str(payload.get("command") or "")
    file_path = str(payload.get("file_path") or payload.get("path") or "")
    action_hint = str(payload.get("action") or "").lower()

    if command:
        kind = ActionKind.SHELL
    elif file_path and action_hint in {"write", "edit", "create", "delete"}:
        kind = ActionKind.WRITE_FILE
    elif file_path:
        kind = ActionKind.READ_FILE
    else:
        kind = ActionKind.OTHER

    action = Action(
        kind=kind,
        command=command or None,
        path=file_path or None,
        workspace=workspace,
        home=home,
    )
    decision = decide(action, profile)
    result = decision.as_hook_response()
    result["rule_id"] = decision.rule_id
    result["reason"] = decision.reason

    # D017/D023: wrap mode = require scope run. Deny unwrapped shell; allow properly scoped.
    if (
        decision.effect == Effect.ALLOW
        and kind == ActionKind.SHELL
        and command
        and wrap_enabled_from_env()
    ):
        deny = require_scope_run_decision(
            command, workspace=workspace, roots=roots, home=home
        )
        if deny is not None:
            result = deny
        # Already wrapped with matching -w: keep allow from policy.

    _log_decision(payload, result, profile_name=profile.name.value)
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
