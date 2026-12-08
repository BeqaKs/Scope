"""Codex hook trust detection (D033/D034) — read-only; never auto-write trust.

Codex 0.173 stores per-hook trust in ``~/.codex/config.toml`` under
``hooks.state."<key>"``. ``trusted_hash`` must equal the current declaration
hash or Codex skips the unmanaged hook until the user trusts it via ``/hooks``.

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

Scope never writes ``trusted_hash`` and never suggests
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
    "Codex will skip the Scope hook until you trust it:",
    "  1. Run: codex",
    "  2. Type: /hooks",
    "  3. Open PreToolUse, select 'Scope guard'",
    "  4. Check Command is run_codex_guard, then trust",
    "  5. Re-trust after any hook change (matcher, command, or statusMessage)",
    "Never use --dangerously-bypass-hook-trust; Scope never auto-writes trust.",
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
            "Codex skips untrusted hooks (full bypass) — run `codex`, type `/hooks`, "
            "select 'Scope guard', then trust. Never use --dangerously-bypass-hook-trust"
        )
    elif trusted_hash != current_hash:
        status = CodexHookTrustStatus.STALE
        detail = (
            "INACTIVE: hooks.state trusted_hash is stale after a hook change; "
            "re-open `/hooks` and re-trust 'Scope guard' "
            "(never use --dangerously-bypass-hook-trust)"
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
