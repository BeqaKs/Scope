"""Deterministic policy engine — no LLM in the authorize path."""

from __future__ import annotations

import re
from pathlib import Path

from scope.config.profiles import Profile, ProfileName, get_profile
from scope.core.models import Action, ActionKind, Decision, Effect, EvidenceKind

# Paths under $HOME that must not be read/written by agent tools (relative).
DEFAULT_PROTECTED_RELATIVE = (
    ".ssh",
    ".aws",
    ".gnupg",
    ".config/gcloud",
    ".kube",
    ".netrc",
    ".npmrc",
    "Library/Keychains",
    "Library/Keychain",
)

LOGIN_RC_NAMES = (
    ".profile",
    ".zprofile",
    ".zshrc",
    ".bash_profile",
    ".bashrc",
)

DESTRUCTIVE_RE = re.compile(
    r"(?i)(^|[\s;|&])(rm\s+-rf\s+/(?:\s|$)|mkfs\.|dd\s+if=.*of=/dev/|"
    r":\(\)\{:\|:&\};:|shutdown\b|reboot\b|diskutil\s+erase)"
)


def protected_paths(home: Path, extra_markers: list[str] | None = None) -> list[Path]:
    home = home.expanduser().resolve()
    paths = [home / rel for rel in DEFAULT_PROTECTED_RELATIVE]
    # Marker strings that look like path suffixes become home-relative when possible.
    for marker in extra_markers or []:
        if marker.startswith(".") or "/" in marker:
            # e.g. ".aws/credentials" → home / that
            cleaned = marker.strip("/")
            if cleaned:
                paths.append(home / cleaned)
    return paths


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _path_is_protected(path: Path, home: Path, profile: Profile) -> bool:
    resolved = path.expanduser()
    try:
        resolved = resolved.resolve()
    except OSError:
        resolved = Path(os_path_norm(str(resolved)))
    for protected in protected_paths(home, profile.sensitive_markers):
        try:
            pref = protected.resolve()
        except OSError:
            pref = protected
        if resolved == pref or _is_under(resolved, pref):
            return True
        # Also catch marker substrings in the path string (symlink-safe-ish advisory).
    text = str(resolved)
    for marker in profile.sensitive_markers:
        if marker and marker in text:
            return True
    return False


def os_path_norm(value: str) -> str:
    return str(Path(value).expanduser())


def decide(action: Action, profile: Profile | ProfileName | str | None = None) -> Decision:
    """Return an allow/deny decision. Never returns ask (D015)."""
    if profile is None:
        prof = get_profile(ProfileName.BALANCED)
    elif isinstance(profile, Profile):
        prof = profile
    else:
        prof = get_profile(profile)

    workspace = action.workspace.expanduser().resolve()
    home = action.home.expanduser().resolve()

    # --- path based ---
    if action.path:
        raw = Path(action.path).expanduser()
        try:
            target = raw.resolve()
        except OSError:
            target = raw

        if action.kind in {ActionKind.READ_FILE, ActionKind.WRITE_FILE, ActionKind.OTHER}:
            if _path_is_protected(target, home, prof):
                return Decision(
                    effect=Effect.DENY,
                    reason=f"protected path: {target}",
                    rule_id="fs.protected",
                    evidence=EvidenceKind.INFERRED,
                    permission="deny",
                )
            # .env outside workspace
            if target.name == ".env" or target.name.startswith(".env."):
                if not _is_under(target, workspace):
                    return Decision(
                        effect=Effect.DENY,
                        reason="`.env` outside workspace is restricted",
                        rule_id="fs.env_outside_workspace",
                        evidence=EvidenceKind.INFERRED,
                        permission="deny",
                    )
            if action.kind == ActionKind.WRITE_FILE and not _is_under(target, workspace):
                # Login rc: never writable
                if target.name in LOGIN_RC_NAMES and target.parent == home:
                    return Decision(
                        effect=Effect.DENY,
                        reason="login-shell rc files are read-only under Scope",
                        rule_id="fs.login_rc_readonly",
                        evidence=EvidenceKind.INFERRED,
                        permission="deny",
                    )
                return Decision(
                    effect=Effect.DENY,
                    reason="write outside workspace is restricted",
                    rule_id="fs.write_outside_workspace",
                    evidence=EvidenceKind.INFERRED,
                    permission="deny",
                )

    # --- shell ---
    if action.kind == ActionKind.SHELL and action.command:
        cmd = action.command
        # Protected path intent in the command string (paired with OS wrap; not sole boundary).
        for marker in prof.sensitive_markers:
            if marker and marker in cmd:
                return Decision(
                    effect=Effect.DENY,
                    reason=f"sensitive path intent in command ({marker})",
                    rule_id="shell.sensitive_marker",
                    evidence=EvidenceKind.INFERRED,
                    permission="deny",
                )
        if prof.block_destructive_shell and DESTRUCTIVE_RE.search(cmd):
            return Decision(
                effect=Effect.DENY,
                reason="destructive shell pattern",
                rule_id="shell.destructive",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )

    if action.kind == ActionKind.NETWORK:
        return Decision(
            effect=Effect.DENY,
            reason="network not granted by Scope OS wrap policy (where enforced)",
            rule_id="net.default_deny",
            evidence=EvidenceKind.INFERRED,
            permission="deny",
        )

    return Decision(
        effect=Effect.ALLOW,
        reason="permitted by profile policy",
        rule_id="default.allow",
        evidence=EvidenceKind.INFERRED,
        permission="allow",
    )
