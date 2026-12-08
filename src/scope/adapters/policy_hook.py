"""Shared hook→policy evaluation used by Cursor and Claude Code adapters."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from scope.adapters.cursor.wrap_shell import (
    collect_workspace_roots,
    require_scope_run_decision,
    select_hook_workspace,
    wrap_enabled_from_env,
)
from scope.config.paths import scope_paths
from scope.config.profiles import get_profile
from scope.config.state import load_state
from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide
from scope.core.workspace_sanity import is_unsafe_workspace, unsafe_workspace_hook_response

_KNOWN_EVENTS = frozenset(
    {
        "",
        "beforeShellExecution",
        "beforeReadFile",
        "beforeMCPExecution",
        "afterFileEdit",
        "beforeSubmitPrompt",
        "sessionStart",
        "preToolUse",
        "postToolUse",
        "PreToolUse",
        "PostToolUse",
        "BeforeTool",
    }
)


def load_hook_context(
    payload: dict[str, Any] | None = None,
) -> tuple[Any, Path, Path | None, list[Path], str]:
    paths = scope_paths()
    state = load_state(paths)
    profile_name = os.environ.get("SCOPE_PROFILE") or (
        state.profile.value if state else "balanced"
    )
    profile = get_profile(profile_name)
    home = paths.home
    payload = payload or {}
    workspace, source = select_hook_workspace(payload, home=home)
    roots = collect_workspace_roots(payload=payload, home=home)
    if workspace is not None and workspace not in roots:
        roots = [workspace, *roots]
    return profile, home, workspace, roots, source


def evaluate_policy_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Deterministic allow/deny for shell and file tools (no provider I/O)."""
    event = str(payload.get("hook_event_name") or payload.get("event") or "")
    if event and event not in _KNOWN_EVENTS:
        return {
            "permission": "deny",
            "user_message": f"Scope: unknown hook event ({event})",
            "agent_message": "Scope fail-closed: unrecognized hook event.",
            "rule_id": "hook.unknown_event",
            "reason": f"unknown hook event ({event})",
        }

    profile, home, workspace, roots, _ws_source = load_hook_context(payload)
    command = str(payload.get("command") or "")
    file_path = str(payload.get("file_path") or payload.get("path") or "")
    action_hint = str(payload.get("action") or "").lower()
    tool_name = str(payload.get("tool_name") or payload.get("toolName") or "")
    profile_label = (
        profile.name.value if hasattr(profile.name, "value") else str(profile.name)
    )
    # Cursor MCP: default-deny unknown tools (D080). Opt out via rules.toml [mcp].
    if event == "beforeMCPExecution":
        from scope.config.rules import load_mcp_unknown_mode

        mcp_mode = load_mcp_unknown_mode(home=home, workspace=workspace)
        if mcp_mode != "allow":
            return {
                "permission": "deny",
                "user_message": (
                    "Scope: MCP tool blocked (unknown MCP default-deny). "
                    "Use `scope mcp-proxy` or set [mcp] unknown = \"allow\" in "
                    "~/.scope/rules.toml to opt out."
                ),
                "agent_message": (
                    "Scope fail-closed: unknown MCP tools are denied unless "
                    "explicitly allowed in rules.toml."
                ),
                "rule_id": "mcp.default_deny",
                "reason": "unknown MCP tool default-deny",
                "_profile_name": profile_label,
            }

    if workspace is None or is_unsafe_workspace(workspace, home=home)[0]:
        detail = (
            "no safe workspace_roots/cwd"
            if workspace is None
            else is_unsafe_workspace(workspace, home=home)[1]
        )
        return unsafe_workspace_hook_response(detail=detail)

    if action_hint == "network" or tool_name in {"WebFetch", "WebSearch"}:
        kind = ActionKind.NETWORK
    elif command:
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
    if decision.rule_name:
        result["rule_name"] = decision.rule_name
    result["_profile_name"] = profile.name.value
    result["_workspace_source"] = _ws_source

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
            deny["_profile_name"] = profile.name.value
            deny["_workspace_source"] = _ws_source
            return deny

    return result
