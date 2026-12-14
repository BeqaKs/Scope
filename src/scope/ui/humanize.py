"""Event / agent humanizer — port of ScopeBar EventHumanizer (deterministic)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

RULE_PHRASES: dict[str, str] = {
    "fs.write_outside_workspace": "write outside workspace",
    "shell.write_outside_workspace": "shell write outside workspace",
    "fs.protected": "read of protected file",
    "fs.custom_protected": "access to custom protected path",
    "fs.custom_warn": "access to custom warn path",
    "fs.env_outside_workspace": "read of .env outside workspace",
    "fs.login_rc_readonly": "edit of shell startup file",
    "shell.sensitive_path": "shell read of credentials",
    "shell.sensitive_marker": "command touching secrets",
    "shell.secret_read": "shell read of a secret path",
    "shell.destructive": "destructive command",
    "shell.obfuscated_exec": "obfuscated command",
    "shell.require_scope_run": ": shell must run via scope run",
    "net.default_deny": "network access",
    "os.sandbox_deny": "access outside the sandbox",
    "workspace.unsafe": ": no safe workspace",
    "hook.fail_closed": ": hook error, failed closed",
    "hook.timeout": ": guard timed out",
    "hook.python_missing": ": hook Python missing (allowed this turn)",
    "hook.unknown_event": "unknown hook event",
    "hook.apply_patch_unparseable": "unreadable patch",
    "hook.apply_patch_empty": "empty patch",
}

LIFECYCLE_TITLES: dict[str, str] = {
    "apply_profile": "Scope profile applied",
    "setup": "Scope set up",
    "profile": "Scope profile changed",
    "rollback": "Scope rolled back",
    "uninstall": "Scope uninstalled",
}


def agent_key(adapter: str | None) -> str:
    raw = (adapter or "").strip().lower().replace("-", "_")
    if raw in {"claude", "claude_code"}:
        return "claude_code"
    if raw == "gemini":
        return "gemini_cli"
    if raw in {"agy", "antigravity_cli"}:
        return "antigravity"
    return raw


def agent_name(adapter: str | None) -> str:
    key = agent_key(adapter)
    return {
        "cursor": "Cursor",
        "claude_code": "Claude Code",
        "codex": "Codex",
        "devin": "Devin Local",
        "cline": "Cline",
        "gemini_cli": "Gemini CLI",
        "antigravity": "Antigravity CLI",
        "copilot": "GitHub Copilot",
        "kiro": "Kiro",
        "": "Unknown agent",
    }.get(key, _sentence_case(adapter or "unknown"))


def _sentence_case(raw: str) -> str:
    spaced = raw.replace("_", " ")
    return spaced[:1].upper() + spaced[1:] if spaced else spaced


def _kind(event: dict[str, Any]) -> str:
    tool = str(event.get("tool_name") or event.get("tool") or "").lower()
    if tool in {"read", "glob", "grep", "ls", "view"}:
        return "read"
    if tool in {"write", "edit", "multiedit", "notebookedit", "apply_patch"}:
        return "write"
    if tool in {"bash", "shell"}:
        return "shell"
    rule = str(event.get("rule_id") or "")
    if rule.startswith("shell."):
        return "shell"
    if rule in {"fs.write_outside_workspace", "fs.login_rc_readonly"} or rule.startswith(
        "hook.apply_patch"
    ):
        return "write"
    if rule.startswith("fs."):
        return "read"
    if event.get("command"):
        return "shell"
    if event.get("path"):
        return "read"
    return "other"


def _outcome(event: dict[str, Any]) -> str:
    perm = str(event.get("permission") or event.get("effect") or "").lower()
    if perm == "ask":
        return "ask"
    if event.get("blocked") is True or perm == "deny":
        return "deny"
    return "allow"


def _is_ssh_key(path: str | None) -> bool:
    if not path:
        return False
    name = path.rsplit("/", 1)[-1]
    return "/.ssh/" in path and name.startswith("id_")


def event_title(event: dict[str, Any]) -> str:
    etype = str(event.get("type") or "")
    rule = str(event.get("rule_id") or "")
    if etype in LIFECYCLE_TITLES and not rule:
        return LIFECYCLE_TITLES[etype]
    if etype == "os_verify":
        return "OS sandbox check failed" if event.get("blocked") else "OS sandbox check passed"
    if rule in {"protection_inactive", "hook.inactive"}:
        return "Protection inactive"
    verb = {"deny": "Blocked", "ask": "Flagged"}.get(_outcome(event), "Allowed")
    rule_name = str(event.get("rule_name") or "").strip()
    if rule in {"fs.custom_protected", "fs.custom_warn"} and rule_name:
        label = "warn path" if rule == "fs.custom_warn" else "protected path"
        return f"{verb} {label} ({rule_name})"
    if rule == "fs.protected":
        is_write = _kind(event) == "write"
        if _is_ssh_key(str(event.get("path") or "") or None):
            return f"{verb} {'write to' if is_write else 'read of'} SSH key"
        return f"{verb} {'write to' if is_write else 'read of'} protected file"
    phrase = RULE_PHRASES.get(rule)
    if phrase is not None:
        return f"{verb}{phrase}" if phrase.startswith(":") else f"{verb} {phrase}"
    if not rule or rule == "default.allow":
        kind = _kind(event)
        if kind == "read":
            return f"{verb} read"
        if kind == "write":
            return f"{verb} write"
        if kind == "shell":
            return f"{verb} command"
        if etype and etype != "policy_decision":
            return _sentence_case(etype)
        return verb
    return f"{verb} by rule {rule}"


def abbreviate_path(path: str, home: str = "") -> str:
    if not path:
        return ""
    if home and path == home:
        return "~"
    if home:
        prefix = home if home.endswith("/") else home + "/"
        if path.startswith(prefix):
            return "~/" + path[len(prefix) :]
    return path


def middle_truncate(text: str, max_len: int) -> str:
    if max_len <= 1 or len(text) <= max_len:
        return text
    keep = max_len - 1
    tail = (keep * 3) // 5
    head = keep - tail
    return text[:head] + "…" + text[-tail:]


def parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def relative_time(ts: str | None, *, now: datetime | None = None) -> str:
    dt = parse_ts(ts)
    if dt is None:
        return ""
    now = now or datetime.now(UTC)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 45:
        return "just now"
    if secs < 3600:
        return f"{max(1, (secs + 30) // 60)}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    return f"{secs // 86400}d ago"


def event_detail(event: dict[str, Any], *, home: str = "", max_len: int = 48) -> str:
    path = event.get("path")
    if path:
        return middle_truncate(abbreviate_path(str(path), home), max_len)
    cmd = event.get("command")
    if cmd:
        return middle_truncate(abbreviate_path(str(cmd), home), max_len)
    reason = event.get("reason") or event.get("detail") or event.get("user_message")
    if reason:
        return middle_truncate(str(reason), max_len)
    return ""


def collapse_events(events: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int]]:
    """Newest-first adjacent duplicates → (event, count)."""
    def key(e: dict[str, Any]) -> tuple:
        return (
            agent_key(str(e.get("adapter") or e.get("agent") or "")),
            str(e.get("rule_id") or ""),
            str(e.get("type") or ""),
            str(e.get("permission") or e.get("effect") or ""),
            str(e.get("path") or ""),
            str(e.get("command") or ""),
            str(e.get("tool_name") or ""),
            str(e.get("severity") or ""),
        )

    out: list[tuple[dict[str, Any], int]] = []
    last: tuple | None = None
    for event in events:
        k = key(event)
        if last is not None and k == last and out:
            ev, n = out[-1]
            out[-1] = (ev, n + 1)
        else:
            out.append((event, 1))
            last = k
    return out


def fix_note(adapter: str, status: str, detail: str = "") -> str | None:
    name = agent_name(adapter)
    d = detail.lower()
    if status == "ok":
        return None
    if status == "inactive":
        if agent_key(adapter) == "codex" or "trust" in d:
            return f"{name} hasn't trusted the hook. In codex, run /hooks and trust Scope guard"
        return f"{name} hook is inactive. Run scope init"
    if status == "missing":
        return f"{name} has no hook. Run scope init"
    if status == "failed":
        if any(x in d for x in ("missing", "not present", "no scope hook")):
            return f"{name} has no hook. Run scope init"
        return f"{name} hook check failed. Run scope doctor"
    return f"{name} status unknown. Run scope doctor"
