"""Codex hook trust detection + consent-based trust write (D033/D034/D078).

Codex 0.173 stores per-hook trust in ``~/.codex/config.toml`` under
``hooks.state."<key>"``. ``trusted_hash`` must equal the current declaration
hash or Codex skips the unmanaged hook until trusted.

Hash recipe (codex-rs 0.173):
  discovery.rs ``hook_hash`` → ``NormalizedHookIdentity`` {event_name + flatten
  MatcherGroup} → ``TomlValue::try_from`` → ``version_for_toml`` (JSON with
  recursively sorted object keys, compact encode, ``sha256:<hex>``).

Command hooks normalize ``timeout`` to 600 when unset; ``async`` defaults
false; ``statusMessage`` is part of ``HookHandlerConfig`` and is included in
the identity when set (serde rename ``statusMessage``). ``None`` Option fields
are omitted by the TOML serializer. Event label in the state key is snake_case
``pre_tool_use``. State key:
``{hooks.json abs path}:pre_tool_use:{group_index}:{handler_index}``
(indices within ``hooks.PreToolUse``).

Scope may write the same ``hooks.state`` table Codex's ``/hooks`` TUI persists
(``trusted_hash`` + ``enabled``), but only after explicit user consent
(interactive yes, or ``--trust-codex-hooks``). Never suggests
``--dangerously-bypass-hook-trust``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from scope.adapters.codex.hooks_merge import (
    SCOPE_STATUS_MESSAGE,
    is_scope_group,
    is_scope_hook_handler,
    pretooluse_groups,
    read_hooks,
)

DEFAULT_COMMAND_TIMEOUT_SEC = 600
HOOK_EVENT_LABEL = "pre_tool_use"

TRUST_NEXT_STEPS = (
    "Codex will skip the Scope hook until it is trusted:",
    "  Option A: re-run with consent — `scope setup --adapter codex --trust-codex-hooks`",
    "            (or answer yes when `scope init` shows the trust prompt)",
    "  Option B: in Codex, type /hooks → PreToolUse → 'Scope guard' → trust",
    "  Re-trust after any hook change (matcher, command, or statusMessage)",
    "Never use --dangerously-bypass-hook-trust.",
)

TRUST_MANUAL_STEPS = (
    "Trust Scope's Codex hook manually:",
    "  1. Run: codex",
    "  2. Type: /hooks",
    "  3. Open PreToolUse, select 'Scope guard'",
    "  4. Confirm Command ends with run_codex_guard, then trust",
    "  5. Re-trust after any hook change (matcher, command, or statusMessage)",
    "Never use --dangerously-bypass-hook-trust.",
)


class CodexHookTrustStatus(str, Enum):
    ABSENT = "absent"
    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"
    STALE = "stale"


@dataclass(frozen=True)
class CodexHookTrustReport:
    status: CodexHookTrustStatus
    hooks_path: Path
    config_path: Path
    state_key: str | None
    current_hash: str | None
    trusted_hash: str | None
    group_index: int | None
    handler_index: int | None
    matcher: str | None
    command: str | None
    status_message: str | None
    detail: str

    @property
    def is_active(self) -> bool:
        return self.status == CodexHookTrustStatus.TRUSTED


def _canonical_json(value: object) -> object:
    """Mirror fingerprint.rs ``sort_all_objects`` before compact JSON encode."""
    if isinstance(value, dict):
        return {k: _canonical_json(value[k]) for k in sorted(value.keys())}
    if isinstance(value, list):
        return [_canonical_json(item) for item in value]
    return value


def version_for_identity(identity: dict[str, Any]) -> str:
    """``sha256:<hex>`` matching Codex ``version_for_toml`` for plain JSON types."""
    canonical = _canonical_json(identity)
    serialized = json.dumps(canonical, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    return f"sha256:{hashlib.sha256(serialized).hexdigest()}"


def normalized_command_hook_identity(
    *,
    command: str,
    matcher: str | None,
    event_name: str = HOOK_EVENT_LABEL,
    timeout_sec: int = DEFAULT_COMMAND_TIMEOUT_SEC,
    async_: bool = False,
    status_message: str | None = None,
) -> dict[str, Any]:
    """Build the NormalizedHookIdentity shape Codex hashes for a command hook.

    ``statusMessage`` is a real ``HookHandlerConfig`` field (0.173) and is
    included in the hash when set — see discovery.rs ``hook_hash``.
    """
    handler: dict[str, Any] = {
        "type": "command",
        "command": command,
        "timeout": timeout_sec,
        "async": async_,
    }
    if status_message is not None:
        handler["statusMessage"] = status_message
    identity: dict[str, Any] = {
        "event_name": event_name,
        "hooks": [handler],
    }
    if matcher is not None:
        identity["matcher"] = matcher
    return identity


def compute_scope_hook_hash(
    *,
    command: str,
    matcher: str | None,
    status_message: str | None = SCOPE_STATUS_MESSAGE,
) -> str:
    return version_for_identity(
        normalized_command_hook_identity(
            command=command,
            matcher=matcher,
            status_message=status_message,
        )
    )


def hook_state_key(hooks_path: Path, group_index: int, handler_index: int) -> str:
    """Persisted config-state key — ``hook_key`` in codex-rs/hooks/src/lib.rs."""
    return f"{hooks_path}:{HOOK_EVENT_LABEL}:{group_index}:{handler_index}"


def find_scope_hook_indices(
    hooks_doc: dict[str, Any] | None,
) -> tuple[int, int, str | None, str, str | None] | None:
    """Return (group_index, handler_index, matcher, command, status_message)."""
    groups = pretooluse_groups(hooks_doc)
    for group_index, group in enumerate(groups):
        if not is_scope_group(group):
            continue
        if not isinstance(group, dict):
            continue
        hooks = group.get("hooks")
        if not isinstance(hooks, list):
            continue
        matcher = group.get("matcher")
        matcher_s = str(matcher) if matcher is not None else None
        for handler_index, handler in enumerate(hooks):
            if not is_scope_hook_handler(handler):
                continue
            if not isinstance(handler, dict):
                continue
            command = str(handler.get("command") or "")
            if not command:
                continue
            status_raw = handler.get("statusMessage")
            if status_raw is None:
                status_raw = handler.get("status_message")
            status_s = str(status_raw) if status_raw is not None else None
            return group_index, handler_index, matcher_s, command, status_s
    return None


_TRUSTED_HASH_RE = re.compile(
    r'(?m)^[ \t]*trusted_hash[ \t]*=[ \t]*["\']([^"\']+)["\']'
)


def read_trusted_hash(config_text: str, state_key: str) -> str | None:
    """Read ``hooks.state."<key>".trusted_hash`` without rewriting config.toml."""
    try:
        import tomllib
    except ImportError:  # pragma: no cover
        import tomli as tomllib  # type: ignore

    try:
        data = tomllib.loads(config_text)
    except Exception:  # noqa: BLE001
        return _scan_trusted_hash(config_text, state_key)

    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return None
    state = hooks.get("state")
    if not isinstance(state, dict):
        return None
    entry = state.get(state_key)
    if not isinstance(entry, dict):
        return None
    trusted = entry.get("trusted_hash")
    return str(trusted) if isinstance(trusted, str) and trusted else None


def _scan_trusted_hash(config_text: str, state_key: str) -> str | None:
    escaped = re.escape(state_key)
    header = re.compile(
        rf'(?ms)^[ \t]*\[hooks\.state\.(?:"{escaped}"|\'{escaped}\'|{re.escape(state_key)})\][ \t]*\n(.*?)(?=^[ \t]*\[|\Z)'
    )
    m = header.search(config_text)
    if not m:
        return None
    block = m.group(1)
    hm = _TRUSTED_HASH_RE.search(block)
    return hm.group(1) if hm else None


def inspect_codex_hook_trust(
    *,
    hooks_path: Path,
    config_path: Path,
    hooks_doc: dict[str, Any] | None = None,
) -> CodexHookTrustReport:
    """Detect whether Codex would run the Scope PreToolUse hook."""
    doc = hooks_doc if hooks_doc is not None else read_hooks(hooks_path)
    found = find_scope_hook_indices(doc)
    if found is None:
        return CodexHookTrustReport(
            status=CodexHookTrustStatus.ABSENT,
            hooks_path=hooks_path,
            config_path=config_path,
            state_key=None,
            current_hash=None,
            trusted_hash=None,
            group_index=None,
            handler_index=None,
            matcher=None,
            command=None,
            status_message=None,
            detail="no Scope hooks.json PreToolUse entry",
        )

    group_index, handler_index, matcher, command, status_message = found
    resolved_hooks = hooks_path if hooks_path.is_absolute() else hooks_path.resolve()
    state_key = hook_state_key(resolved_hooks, group_index, handler_index)
    current_hash = compute_scope_hook_hash(
        command=command,
        matcher=matcher,
        status_message=status_message,
    )

    trusted_hash: str | None = None
    if config_path.is_file():
        trusted_hash = read_trusted_hash(
            config_path.read_text(encoding="utf-8"), state_key
        )

    if trusted_hash is None:
        status = CodexHookTrustStatus.UNTRUSTED
        detail = (
            "INACTIVE: no matching hooks.state trusted_hash for the Scope hook; "
            "Codex skips untrusted hooks (full bypass) — run "
            "`scope setup --adapter codex --trust-codex-hooks` (or /hooks → "
            "Scope guard → trust). Never use --dangerously-bypass-hook-trust"
        )
    elif trusted_hash != current_hash:
        status = CodexHookTrustStatus.STALE
        detail = (
            "INACTIVE: hooks.state trusted_hash is stale after a hook change; "
            "re-run with --trust-codex-hooks or re-open `/hooks` and re-trust "
            "'Scope guard' (never use --dangerously-bypass-hook-trust)"
        )
    else:
        status = CodexHookTrustStatus.TRUSTED
        detail = (
            "ok: trusted_hash matches current Scope hook declaration "
            "(live CLI enforcement still unverified)"
        )

    return CodexHookTrustReport(
        status=status,
        hooks_path=resolved_hooks,
        config_path=config_path,
        state_key=state_key,
        current_hash=current_hash,
        trusted_hash=trusted_hash,
        group_index=group_index,
        handler_index=handler_index,
        matcher=matcher,
        command=command,
        status_message=status_message,
        detail=detail,
    )


_SINGLE_STATE_TABLE_RE = re.compile(
    r"(?m)^[ \t]*\[hooks\.state\.(?:\"([^\"]+)\"|'([^']+)')\][ \t]*\n"
    r"(?:(?!^[ \t]*\[)[^\n]*\n)*"
)


def _remove_state_table(config_text: str, state_key: str) -> str:
    def _keep(match: re.Match[str]) -> str:
        key = match.group(1) if match.group(1) is not None else match.group(2)
        if key == state_key:
            return ""
        return match.group(0)

    return _SINGLE_STATE_TABLE_RE.sub(_keep, config_text)


def format_trust_consent_lines(report: CodexHookTrustReport) -> list[str]:
    """Lines shown before asking the user to record Codex hook trust."""
    cmd = report.command or "(unknown command)"
    digest = report.current_hash or "(hash unavailable)"
    key = report.state_key or "(no state key)"
    status = report.status.value
    lines = [
        "Codex will not run the Scope PreToolUse hook until it is trusted.",
        "Scope can record the same hooks.state trust entry Codex's /hooks UI writes.",
        f"  status:  {status}",
        f"  command: {cmd}",
        f"  hash:    {digest}",
        f"  key:     {key}",
        "Never use --dangerously-bypass-hook-trust.",
    ]
    return lines


def upsert_hook_trust_block(
    config_text: str,
    state_key: str,
    trusted_hash: str,
    *,
    enabled: bool = True,
) -> str:
    """Insert or replace ``[hooks.state."<key>"]`` with matching trusted_hash.

    Mirrors the on-disk shape Codex's TUI persists via ``config/batchWrite``
    (``trusted_hash`` + ``enabled``). Idempotent when values already match.
    """
    existing = read_trusted_hash(config_text, state_key)
    enabled_re = re.compile(
        rf'(?ms)^[ \t]*\[hooks\.state\.(?:"{re.escape(state_key)}"|'
        rf"'{re.escape(state_key)}')\][ \t]*\n(.*?)(?=^[ \t]*\[|\Z)"
    )
    enabled_ok = False
    m = enabled_re.search(config_text)
    if m:
        block = m.group(1)
        em = re.search(
            r'(?m)^[ \t]*enabled[ \t]*=[ \t]*(true|false)\b',
            block,
            flags=re.IGNORECASE,
        )
        if em and em.group(1).lower() == ("true" if enabled else "false"):
            enabled_ok = True
        elif em is None and enabled:
            # Codex treats missing enabled as not-disabled; treat as ok when trusting.
            enabled_ok = True
    if existing == trusted_hash and enabled_ok:
        return config_text

    out = _remove_state_table(config_text, state_key)
    if out and not out.endswith("\n"):
        out += "\n"
    if out and not out.endswith("\n\n"):
        # Keep a blank line before the trust table when content precedes it.
        if out.strip():
            out = out.rstrip("\n") + "\n\n"
    enabled_lit = "true" if enabled else "false"
    out += (
        f'[hooks.state."{state_key}"]\n'
        f'trusted_hash = "{trusted_hash}"\n'
        f"enabled = {enabled_lit}\n"
    )
    return out


def write_scope_hook_trust(
    *,
    hooks_path: Path,
    config_path: Path,
    hooks_doc: dict[str, Any] | None = None,
) -> CodexHookTrustReport:
    """Persist trust for the Scope PreToolUse hook (caller obtained consent).

    Raises ``FileNotFoundError`` / ``ValueError`` when there is no Scope hook
    or the current hash cannot be computed.
    """
    from scope.adapters.codex.config_merge import write_toml

    report = inspect_codex_hook_trust(
        hooks_path=hooks_path,
        config_path=config_path,
        hooks_doc=hooks_doc,
    )
    if report.status == CodexHookTrustStatus.ABSENT:
        raise FileNotFoundError(
            f"No Scope PreToolUse hook in {hooks_path}; install hooks first"
        )
    if not report.state_key or not report.current_hash:
        raise ValueError("Cannot compute Codex hook trust key/hash for Scope hook")

    if report.status == CodexHookTrustStatus.TRUSTED:
        return report

    existing = (
        config_path.read_text(encoding="utf-8") if config_path.is_file() else ""
    )
    updated = upsert_hook_trust_block(
        existing, report.state_key, report.current_hash, enabled=True
    )
    write_toml(config_path, updated)
    return inspect_codex_hook_trust(
        hooks_path=hooks_path,
        config_path=config_path,
        hooks_doc=hooks_doc,
    )


def clear_scope_hook_trust(
    *,
    hooks_path: Path,
    config_path: Path,
) -> bool:
    """Remove Scope-owned ``hooks.state`` trust tables. Returns True if changed."""
    from scope.adapters.codex.config_merge import (
        strip_scope_hook_trust_blocks,
        write_toml,
    )

    if not config_path.is_file():
        return False
    existing = config_path.read_text(encoding="utf-8")
    cleared = strip_scope_hook_trust_blocks(existing, hooks_path)
    if cleared == existing:
        return False
    write_toml(config_path, cleared)
    return True


def maybe_trust_codex_hooks(
    *,
    hooks_path: Path,
    config_path: Path,
    trust_flag: bool,
    prompt: bool,
    echo_lines=None,
    confirm=None,
) -> CodexHookTrustReport | None:
    """Record trust when ``trust_flag`` or interactive ``prompt`` + confirm.

    ``echo_lines`` / ``confirm`` are injectable for tests (``confirm`` returns bool).
    Returns the post-action trust report, or ``None`` when skipped / no hook.
    """
    report = inspect_codex_hook_trust(
        hooks_path=hooks_path, config_path=config_path
    )
    if report.status == CodexHookTrustStatus.ABSENT:
        return None
    if report.status == CodexHookTrustStatus.TRUSTED:
        return report

    lines = format_trust_consent_lines(report)
    if echo_lines is not None:
        echo_lines(lines)
    else:
        for line in lines:
            print(line)

    do_write = bool(trust_flag)
    if not do_write and prompt:
        if confirm is not None:
            do_write = bool(confirm())
        else:
            raw = input("Record Codex trust for this Scope hook now? [y/N] ").strip().lower()
            do_write = raw in {"y", "yes"}

    if not do_write:
        return report

    return write_scope_hook_trust(hooks_path=hooks_path, config_path=config_path)
