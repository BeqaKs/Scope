"""Shared guard entrypoint for file-hook agents (stdin JSON → policy → agent wire)."""

from __future__ import annotations

import contextlib
import json
import sys
import traceback
from collections.abc import Callable
from typing import Any

from scope.adapters.hook_wire import result_reason, wire_for_adapter
from scope.adapters.pretool_normalize import evaluate_pretool

_MAX_STDIN_BYTES = 1_000_000


def log_decision(
    adapter: str,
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

        fields: dict[str, Any] = {
            "adapter": adapter,
            "profile": profile_name,
            "permission": result.get("permission"),
            "rule_id": result.get("rule_id"),
            "reason": result.get("reason")
            or result.get("user_message")
            or result.get("agent_message")
            or "",
            "command": str(payload.get("command") or "")[:500],
            "path": str(payload.get("file_path") or "")[:500],
            "tool_name": str(payload.get("tool_name") or ""),
            "wrap": result.get("rule_id") == "shell.require_scope_run",
            "wire": "deny" if result.get("permission") == "deny" else "passthrough",
        }
        if result.get("rule_name"):
            fields["rule_name"] = result.get("rule_name")
        if workspace_source:
            fields["workspace_source"] = workspace_source
        paths = scope_paths()
        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "policy_decision",
            evidence=EvidenceKind.INFERRED,
            **fields,
        )
    except Exception:  # noqa: BLE001
        pass


def evaluate_logged(raw: dict[str, Any], *, adapter: str) -> dict[str, Any]:
    result, payload = evaluate_pretool(raw)
    profile_name = str(result.pop("_profile_name", None) or "unknown")
    ws_source = result.pop("_workspace_source", None)
    log_decision(
        adapter,
        payload,
        result,
        profile_name=profile_name,
        workspace_source=str(ws_source) if ws_source else None,
    )
    return result


def run_guard(
    adapter: str,
    evaluate: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> int:
    evaluate_fn = evaluate or (lambda raw: evaluate_logged(raw, adapter=adapter))
    payload: dict[str, Any] = {}
    try:
        raw_text = sys.stdin.read(_MAX_STDIN_BYTES + 1)
        if len(raw_text) > _MAX_STDIN_BYTES:
            raise ValueError("stdin exceeds size limit")
        if not raw_text.strip():
            raise ValueError("empty stdin")
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError("hook payload must be a JSON object")
        payload = parsed
        result = evaluate_fn(payload)
    except Exception as exc:  # noqa: BLE001
        result = {
            "permission": "deny",
            "user_message": f"Scope: hook failed closed ({type(exc).__name__})",
            "agent_message": "Scope policy hook error; denying for safety.",
            "rule_id": "hook.fail_closed",
            "reason": f"hook failed closed ({type(exc).__name__})",
        }
        with contextlib.suppress(OSError):
            print(traceback.format_exc(), file=sys.stderr)
        log_decision(adapter, payload, result, profile_name="unknown")

    wired = wire_for_adapter(adapter, result)
    if wired is None:
        raise ValueError(f"no hook wire registered for adapter {adapter!r}")
    stdout, code = wired
    if stdout:
        try:
            sys.stdout.write(stdout)
        except OSError:
            return 2
    if result.get("permission") == "deny":
        with contextlib.suppress(OSError):
            print(result_reason(result), file=sys.stderr)
    return code
