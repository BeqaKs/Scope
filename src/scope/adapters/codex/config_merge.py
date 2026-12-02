"""Merge Scope profile onto Codex ~/.codex/config.toml without loosening settings.

Codex docs (learn.chatgpt.com): sandbox_mode ∈ {read-only, workspace-write,
danger-full-access}; approval_policy ∈ {on-request, never, granular…}.
Scope only tightens. Surgical text edits preserve unrelated keys and comments.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from scope.config.profiles import ProfileName

SANDBOX_ORDER = ("read-only", "workspace-write", "danger-full-access")

# Profile → desired sandbox (may be tightened further if user already stricter).
PROFILE_SANDBOX: dict[ProfileName, str] = {
    ProfileName.STRICT: "read-only",
    ProfileName.BALANCED: "workspace-write",
    ProfileName.AUTONOMOUS: "workspace-write",
}

# Prefer on-request over never (never is looser for dangerous ops).
PROFILE_APPROVAL: dict[ProfileName, str] = {
    ProfileName.STRICT: "on-request",
    ProfileName.BALANCED: "on-request",
    ProfileName.AUTONOMOUS: "on-request",
}


def sandbox_rank(mode: str | None) -> int:
    if mode is None:
        return len(SANDBOX_ORDER)  # treat missing as loosest for tighten-from-target
    try:
        return SANDBOX_ORDER.index(mode)
    except ValueError:
        return len(SANDBOX_ORDER)


def tighten_sandbox(current: str | None, target: str) -> str:
    """Return the stricter of current and target (lower index = stricter)."""
    if current is None:
        return target
    if sandbox_rank(current) <= sandbox_rank(target):
        return current
    return target


def tighten_approval(current: str | None, target: str) -> str | None:
    """Never move on-request → never. Leave granular tables alone (return None)."""
    if current is None:
        return target
    if current.strip().startswith("{"):
        return None  # granular — do not rewrite
    if current == "on-request":
        return "on-request"  # already strict enough; never loosen to never
    if current == "never":
        return target  # tighten never → on-request when profile asks
    # Unknown string — leave unchanged
    return None


_SANDBOX_RE = re.compile(
    r'(?m)^([ \t]*sandbox_mode[ \t]*=[ \t]*)(["\']?)([\w-]+)(["\']?)([ \t]*)$'
)
_APPROVAL_RE = re.compile(
    r'(?m)^([ \t]*approval_policy[ \t]*=[ \t]*)(.+?)([ \t]*)$'
)


def read_string_setting(text: str, key: str) -> str | None:
    if key == "sandbox_mode":
        m = _SANDBOX_RE.search(text)
        return m.group(3) if m else None
    if key == "approval_policy":
        m = _APPROVAL_RE.search(text)
        if not m:
            return None
        raw = m.group(2).strip()
        if raw.startswith("{"):
            return raw
        return raw.strip("\"'")
    return None


def apply_profile_to_toml(text: str, profile: ProfileName) -> tuple[str, list[str]]:
    """Return (new_text, changed_keys). Preserves unrelated content."""
    target_sb = PROFILE_SANDBOX[profile]
    target_ap = PROFILE_APPROVAL[profile]
    changed: list[str] = []

    cur_sb = read_string_setting(text, "sandbox_mode")
    new_sb = tighten_sandbox(cur_sb, target_sb)
    cur_ap = read_string_setting(text, "approval_policy")
    new_ap = tighten_approval(cur_ap, target_ap)

    out = text
    if not out.endswith("\n") and out:
        out += "\n"

    if _SANDBOX_RE.search(out):
        if new_sb != cur_sb:
            out = _SANDBOX_RE.sub(
                lambda m: f'{m.group(1)}"{new_sb}"',
                out,
                count=1,
            )
            changed.append("sandbox_mode")
    else:
        out += f'\nsandbox_mode = "{new_sb}"\n'
        changed.append("sandbox_mode")

    if new_ap is not None:
        if _APPROVAL_RE.search(out):
            if new_ap != cur_ap:
                out = _APPROVAL_RE.sub(
                    lambda m: f'{m.group(1)}"{new_ap}"',
                    out,
                    count=1,
                )
                changed.append("approval_policy")
        else:
            out += f'approval_policy = "{new_ap}"\n'
            changed.append("approval_policy")

    return out, changed


def write_toml(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# Codex /hooks trust writes [hooks.state."<hooks.json>:pre_tool_use:g:h"] into
# config.toml (D035). That is expected drift for Scope's own hook — strip it
# before rollback conflict hashing; other edits still conflict.
# No DOTALL: table body is line-oriented so the next [section] is not swallowed.
_HOOKS_STATE_TABLE_RE = re.compile(
    r"(?m)^[ \t]*\[hooks\.state\.(?:\"([^\"]+)\"|'([^']+)')\][ \t]*\n"
    r"(?:(?!^[ \t]*\[)[^\n]*\n)*"
)


def strip_hooks_state_keys_with_prefix(text: str, key_prefix: str) -> str:
    """Remove ``[hooks.state."…"]`` tables whose key starts with ``key_prefix``."""

    def _keep(match: re.Match[str]) -> str:
        key = match.group(1) if match.group(1) is not None else match.group(2)
        if key is not None and key.startswith(key_prefix):
            return ""
        return match.group(0)

    return _HOOKS_STATE_TABLE_RE.sub(_keep, text)


def strip_scope_hook_trust_blocks(config_text: str, hooks_path: Path) -> str:
    """Drop trust/state blocks for Scope PreToolUse handlers on this hooks.json."""
    resolved = hooks_path if hooks_path.is_absolute() else hooks_path.resolve()
    prefix = f"{resolved}:pre_tool_use:"
    return strip_hooks_state_keys_with_prefix(config_text, prefix)


def hash_config_ignoring_scope_hook_trust(config_text: str, hooks_path: Path) -> str:
    """SHA-256 of config with Scope ``hooks.state`` trust tables removed (D035)."""
    stripped = strip_scope_hook_trust_blocks(config_text, hooks_path)
    # Trust tables are usually appended; trimming trailing blank lines restores
    # the post-setup file that last_applied hashed (single trailing newline).
    normalized = stripped.rstrip("\n") + ("\n" if stripped.strip() else "")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
