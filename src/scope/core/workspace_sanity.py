"""Hard workspace sanity (D027): never sandbox HOME, /, or protected top-level dirs."""

from __future__ import annotations

import os
from pathlib import Path

UNSAFE_WORKSPACE_RULE = "workspace.unsafe"

_ADAPTER_LABELS = {
    "cursor": "Cursor",
    "claude_code": "Claude Code",
    "claude-code": "Claude Code",
    "codex": "Codex",
    "devin": "Devin Local",
    "cline": "Cline",
    "gemini_cli": "Gemini CLI",
    "copilot": "GitHub Copilot",
    "kiro": "Kiro",
}


def adapter_product_label(adapter: str | None = None) -> str:
    """Human name for the active adapter, or a neutral fallback."""
    raw = (adapter if adapter is not None else os.environ.get("SCOPE_ADAPTER", "")).strip()
    key = raw.lower().replace(" ", "_")
    return _ADAPTER_LABELS.get(key) or _ADAPTER_LABELS.get(key.replace("-", "_")) or ""


def unsafe_workspace_message(*, adapter: str | None = None) -> str:
    """Deny copy for unsafe workspaces — never hard-codes a single product."""
    label = adapter_product_label(adapter)
    where = label if label else "your editor/agent"
    return (
        f"Open a project folder in {where}; Scope won't sandbox your whole home "
        "(or /, /Users, /tmp, or protected home folders)."
    )


# Back-compat alias (neutral wording; prefer unsafe_workspace_message()).
UNSAFE_WORKSPACE_MESSAGE = unsafe_workspace_message()

# Top-level names under $HOME that must never be the workspace root.
_PROTECTED_HOME_TOP = frozenset(
    {
        ".ssh",
        ".cursor",
        ".claude",
        ".codex",
        ".scope",
        ".aws",
        ".gnupg",
        "Library",
        "Desktop",
        "Documents",
        "Downloads",
    }
)

_TMP_ROOTS = frozenset(
    {
        "/tmp",
        "/private/tmp",
        "/var/tmp",
        "/private/var/tmp",
        "/var",
        "/private/var",
    }
)


def normalize_path(path: Path | str) -> Path:
    return Path(path).expanduser().resolve()


def is_unsafe_workspace(
    path: Path | str,
    *,
    home: Path | str | None = None,
) -> tuple[bool, str]:
    """Return (True, reason) when path must not be used as a Scope workspace."""
    try:
        target = normalize_path(path)
    except OSError:
        return True, "unresolvable workspace path"

    home_path = normalize_path(home or os.environ.get("HOME") or Path.home())
    text = str(target).replace("\\", "/")

    if text == "/":
        return True, "workspace is filesystem root"
    if target == home_path:
        return True, "workspace is HOME"
    # Ancestors of HOME (/Users, /, …) — never a project root.
    try:
        if home_path != target and home_path.is_relative_to(target):
            return True, "workspace is an ancestor of HOME"
    except (ValueError, AttributeError):
        # Python <3.9 fallback / path edge
        home_s = str(home_path)
        if home_s != text and home_s.startswith(text.rstrip("/") + "/"):
            return True, "workspace is an ancestor of HOME"

    if text in {"/Users", "/home"}:
        return True, "workspace is a multi-user home root"
    if text in _TMP_ROOTS:
        return True, "workspace is a system temp/var root"

    # Protected top-level dirs under HOME (exact match only).
    try:
        if target.parent == home_path and target.name in _PROTECTED_HOME_TOP:
            return True, f"workspace is protected home path (~/{target.name})"
    except OSError:
        pass

    return False, ""


def refuse_unsafe_workspace(
    path: Path | str,
    *,
    home: Path | str | None = None,
    adapter: str | None = None,
) -> None:
    """Raise ValueError when path is not a safe Scope workspace."""
    bad, reason = is_unsafe_workspace(path, home=home)
    if bad:
        raise ValueError(f"{unsafe_workspace_message(adapter=adapter)} ({reason})")


def unsafe_workspace_hook_response(
    *, detail: str = "", adapter: str | None = None
) -> dict[str, str]:
    """Deny response with NO wrap hint (agents must open a real project folder)."""
    msg = unsafe_workspace_message(adapter=adapter)
    if detail:
        msg = f"{msg} [{detail}]"
    return {
        "permission": "deny",
        "rule_id": UNSAFE_WORKSPACE_RULE,
        "reason": detail or "unsafe workspace",
        "user_message": f"Scope: {msg}",
        "agent_message": msg,
    }


def filter_safe_roots(
    roots: list[Path],
    *,
    home: Path | str | None = None,
) -> list[Path]:
    """Drop unsafe roots from a candidate list (order preserved)."""
    out: list[Path] = []
    for root in roots:
        bad, _ = is_unsafe_workspace(root, home=home)
        if not bad:
            out.append(root)
    return out
