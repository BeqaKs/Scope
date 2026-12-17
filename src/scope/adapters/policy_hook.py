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
        "afterTabFileEdit",
        "beforeSubmitPrompt",
        "sessionStart",
        "preToolUse",
        "postToolUse",
        "PreToolUse",
        "PostToolUse",
        "BeforeTool",
    }
)

_CURSOR_WRITE_TOOLS = frozenset({"Write", "Delete", "write", "delete"})


def _dejson(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text[0] not in '{["':
        return value
    try:
        import json

        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return value
    return parsed if isinstance(parsed, (dict, list, str)) else value


def normalize_cursor_tool_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Map Cursor ``preToolUse`` Write/Delete stdin onto shared policy fields."""
    event = str(payload.get("hook_event_name") or payload.get("event") or "")
    if event != "preToolUse":
        return payload
    tool_name = str(payload.get("tool_name") or payload.get("toolName") or "")
    if tool_name not in _CURSOR_WRITE_TOOLS:
        return payload
    tool_input = _dejson(payload.get("tool_input") or payload.get("toolInput") or {})
    if not isinstance(tool_input, dict):
        tool_input = {}
    file_path = ""
    for key in ("file_path", "filePath", "path", "target_file", "absolute_path"):
        val = tool_input.get(key)
        if val:
            file_path = str(val)
            break
    out = dict(payload)
    out["action"] = "write"
    if file_path:
        out["file_path"] = file_path
    # Carry proposed contents for content scanning when Cursor exposes them.
    for key in ("contents", "content", "file_text", "fileText", "new_string", "text"):
        if key in tool_input and tool_input[key] is not None:
            out["_edit_content"] = str(tool_input[key])
            break
    return out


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
    payload = normalize_cursor_tool_payload(payload)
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
    from scope.adapters.cursor.wrap_shell import _payload_cwd_string

    cwd_raw = _payload_cwd_string(payload)
    cwd: Path | None = None
    if cwd_raw:
        try:
            cwd = Path(cwd_raw).expanduser().resolve()
        except OSError:
            cwd = Path(cwd_raw)
    file_paths: list[str] = []
    if file_path:
        from scope.core.policy import expand_agent_path
        from scope.core.shell_paths import (
            concrete_prefix_from_glob,
            expand_shell_glob_token,
            token_has_shell_glob,
        )

        base = cwd or workspace or home
        if token_has_shell_glob(file_path):
            for hit in expand_shell_glob_token(file_path, base=base):
                file_paths.append(str(hit))
            prefix = concrete_prefix_from_glob(file_path)
            if prefix:
                file_paths.append(str(expand_agent_path(prefix, home=home, base=base)))
        if not file_paths:
            file_paths.append(str(expand_agent_path(file_path, home=home, base=base)))
        file_path = file_paths[0]
    profile_label = (
        profile.name.value if hasattr(profile.name, "value") else str(profile.name)
    )

    # afterFileEdit / afterTabFileEdit: inspect + revert (cannot pre-block).
    from scope.adapters.cursor.edit_hook import handle_after_edit, is_edit_event

    if is_edit_event(event):
        if workspace is None or is_unsafe_workspace(workspace, home=home)[0]:
            detail = (
                "no safe workspace_roots/cwd"
                if workspace is None
                else is_unsafe_workspace(workspace, home=home)[1]
            )
            return unsafe_workspace_hook_response(detail=detail)
        result = handle_after_edit(
            payload, profile=profile, home=home, workspace=workspace
        )
        result["_workspace_source"] = _ws_source
        return result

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

    # Secret paths (D090): classify before the unsafe-workspace short-circuit
    # so HOME cwd still surfaces shell.secret_read / fs.protected as severe/high.
    probe_ws = workspace if workspace is not None else home
    if probe_ws is not None and command:
        from scope.core.policy import shell_secret_path_hit

        hit = shell_secret_path_hit(
            command, workspace=probe_ws, home=home, profile=profile
        )
        if hit is not None:
            action = Action(
                kind=ActionKind.SHELL,
                command=command,
                workspace=probe_ws,
                home=home,
                extra={"cwd": str(cwd)} if cwd is not None else {},
            )
            decision = decide(action, profile)
            if decision.rule_id == "shell.secret_read":
                result = decision.as_hook_response()
                result["rule_id"] = decision.rule_id
                result["reason"] = decision.reason
                result["_profile_name"] = profile_label
                result["_workspace_source"] = _ws_source
                return result
    if probe_ws is not None and file_paths and action_hint not in {
        "write",
        "edit",
        "create",
        "delete",
    }:
        from scope.core.policy import path_is_secret

        for candidate in file_paths:
            if path_is_secret(candidate, home, profile, workspace=probe_ws):
                action = Action(
                    kind=ActionKind.READ_FILE,
                    path=candidate,
                    workspace=probe_ws,
                    home=home,
                    extra={"cwd": str(cwd)} if cwd is not None else {},
                )
                decision = decide(action, profile)
                if decision.effect == Effect.DENY:
                    result = decision.as_hook_response()
                    result["rule_id"] = decision.rule_id
                    result["reason"] = decision.reason
                    result["_profile_name"] = profile_label
                    result["_workspace_source"] = _ws_source
                    return result

    # D091: cwd / any workspace root inside a protect rule → deny shell and
    # file tools that touch that tree (bare `ls -la` with workspace=protect).
    # Runs before the unsafe-workspace short-circuit so custom protect wins.
    from scope.config.rules import load_effective_rules
    from scope.core.policy import (
        decision_for_protected_location,
        session_locations_protected,
    )

    session_locs: list[Path | str] = []
    if cwd is not None:
        session_locs.append(cwd)
    if workspace is not None:
        session_locs.append(workspace)
    session_locs.extend(roots)
    custom_rules = load_effective_rules(
        home=home, workspace=workspace if workspace is not None else home
    ).rules
    if command or file_path or action_hint in {"write", "edit", "create", "delete", "read"}:
        op = (
            "shell"
            if command
            else ("write" if action_hint in {"write", "edit", "create", "delete"} else "read")
        )
        loc_hit = session_locations_protected(
            session_locs,
            home=home,
            profile=profile,
            rules=custom_rules,
            op=op,
        )
        if loc_hit is not None and command:
            result = loc_hit.as_hook_response()
            result["rule_id"] = loc_hit.rule_id
            result["reason"] = loc_hit.reason
            if loc_hit.rule_name:
                result["rule_name"] = loc_hit.rule_name
            result["_profile_name"] = profile_label
            result["_workspace_source"] = _ws_source
            return result
        if loc_hit is not None and not file_path:
            result = loc_hit.as_hook_response()
            result["rule_id"] = loc_hit.rule_id
            result["reason"] = loc_hit.reason
            if loc_hit.rule_name:
                result["rule_name"] = loc_hit.rule_name
            result["_profile_name"] = profile_label
            result["_workspace_source"] = _ws_source
            return result
        for candidate in file_paths or ([file_path] if file_path else []):
            path_hit = decision_for_protected_location(
                candidate,
                home=home,
                profile=profile,
                rules=custom_rules,
                op=op,
            )
            if path_hit is not None:
                result = path_hit.as_hook_response()
                result["rule_id"] = path_hit.rule_id
                result["reason"] = path_hit.reason
                if path_hit.rule_name:
                    result["rule_name"] = path_hit.rule_name
                result["_profile_name"] = profile_label
                result["_workspace_source"] = _ws_source
                return result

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
    elif (
        event == "preToolUse"
        and tool_name in _CURSOR_WRITE_TOOLS
        and not file_path
    ):
        return {
            "permission": "deny",
            "user_message": "Scope: Write/Delete missing file path",
            "agent_message": "Scope fail-closed: preToolUse Write/Delete without path.",
            "rule_id": "hook.write_missing_path",
            "reason": "preToolUse Write/Delete missing file path",
            "_profile_name": profile_label,
            "_workspace_source": _ws_source,
        }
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
        extra={"cwd": str(cwd)} if cwd is not None else {},
    )
    decision = decide(action, profile)

    # preToolUse Write may expose contents — scan before allowing.
    edit_content = payload.get("_edit_content")
    if (
        decision.effect == Effect.ALLOW
        and kind == ActionKind.WRITE_FILE
        and isinstance(edit_content, str)
        and edit_content
    ):
        from scope.adapters.cursor.edit_hook import scan_edit_content

        content_hit = scan_edit_content(edit_content)
        if content_hit is not None:
            decision = content_hit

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
