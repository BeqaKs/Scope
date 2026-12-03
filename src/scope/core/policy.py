"""Deterministic policy engine — no LLM in the authorize path."""

from __future__ import annotations

import re
from pathlib import Path

from scope.config.profiles import Profile, ProfileName, get_profile
from scope.core.models import Action, ActionKind, Decision, Effect, EvidenceKind

# Paths under $HOME that must not be read/written by agent tools (relative).
# Full trees for credentials + Scope/Cursor. Claude/Codex: config files only
# (D053) — see AGENT_CONFIG_PROTECTED_RELATIVE.
DEFAULT_PROTECTED_RELATIVE = (
    ".ssh",
    ".aws",
    ".gnupg",
    ".config/gcloud",
    ".config/gh",
    ".kube",
    ".netrc",
    ".npmrc",
    ".cursor",
    ".scope",
    "Library/Keychains",
    "Library/Keychain",
)

# Hook / settings / permission files only — not the whole ~/.claude or ~/.codex tree.
AGENT_CONFIG_PROTECTED_RELATIVE = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".codex/hooks.json",
    ".codex/config.toml",
    ".config/devin/config.json",
    ".devin/hooks.v1.json",
    ".cline/hooks/PreToolUse.sh",
    ".clinerules/hooks/PreToolUse",
    ".gemini/settings.json",
    ".copilot/hooks/scope-guard.json",
    ".kiro/hooks/scope-guard.json",
)

LOGIN_RC_NAMES = (
    ".profile",
    ".zprofile",
    ".zshrc",
    ".bash_profile",
    ".bashrc",
)

DESTRUCTIVE_RE = re.compile(
    r"(?i)(^|[\s;|&])(rm\s+-rf\s+(/|~|\$HOME)(?:\s|$)|mkfs\.|dd\s+if=.*of=/dev/|"
    r":\(\)\{:\|:&\};:|shutdown\b|reboot\b|diskutil\s+erase)"
)

# Pipe-to-shell / decode-and-exec patterns (hook layer; pair with OS wrap).
OBFUSCATED_EXEC_RE = re.compile(
    r"(?i)(curl\s+[^\n|;]+ \|\s*(ba)?sh|wget\s+[^\n|;]+ \|\s*(ba)?sh|"
    r"base64\s+(-d|--decode)[^\n|;]*\|\s*(ba)?sh|"
    r"python3?\s+-c\s+.{0,40}os\.system|"
    r"bash\s+-c\s+['\"][^'\"]*(rm\s+-rf|curl\s+|wget\s+))"
)

SENSITIVE_SHELL_RE = re.compile(
    r"(?i)(~|/|\$HOME|\$\{HOME\})/\.ssh|"
    r"(~|/|\$HOME|\$\{HOME\})/\.aws|"
    r"(~|/|\$HOME|\$\{HOME\})/\.gnupg|"
    r"(~|/|\$HOME|\$\{HOME\})/\.config/(gcloud|gh)|"
    r"(~|/|\$HOME|\$\{HOME\})/\.cursor|"
    # Relative traversal into Scope / Cursor (e.g. ../../.scope/hooks/…).
    r"(?:^|[\s;|&\"'=])(?:\.\./)+\.scope(?:/|[\s\"';|&]|$)|"
    r"(?:^|[\s;|&\"'=])(?:\.\./)+\.cursor(?:/|[\s\"';|&]|$)|"
    r"(~|/|\$HOME|\$\{HOME\})/\.claude/settings(\.local)?\.json|"
    r"(~|/|\$HOME|\$\{HOME\})/\.codex/(hooks\.json|config\.toml)|"
    r"(~|/|\$HOME|\$\{HOME\})/\.gemini/settings\.json|"
    r"(~|/|\$HOME|\$\{HOME\})/\.config/devin(?:/|[\s\"';|&]|$)|"
    r"(~|/|\$HOME|\$\{HOME\})/\.cline/hooks|"
    r"(~|/|\$HOME|\$\{HOME\})/\.copilot/hooks|"
    r"(~|/|\$HOME|\$\{HOME\})/\.kiro/hooks|"
    r"\.clinerules/hooks|"
    r"\.devin/hooks\.v1\.json|"
    r"(~|/|\$HOME|\$\{HOME\})/\.scope|"
    r"id_rsa|id_ed25519|Library/Keychains"
)

# Shell write targets that clearly leave the workspace (redirects / tee / cp|mv|touch|mkdir).
_REDIRECT_WRITE_RE = re.compile(r"(?:^|[\s;|&])(?:>>?)\s*([^\s;|&]+)")
_TEE_WRITE_RE = re.compile(r"(?i)\btee\b(?:\s+-a)?\s+([^\s;|&]+)")
_CP_MV_RE = re.compile(
    r"(?i)\b(?:cp|mv|install)\b(?:\s+-[^\s]+)*\s+\S+\s+([^\s;|&]+)\s*(?:$|[;|&])"
)
_TOUCH_MKDIR_RE = re.compile(
    r"(?i)\b(?:touch|mkdir|chmod|chown)\b(?:\s+-[^\s]+)*\s+([^\s;|&]+)"
)


def _shell_token_looks_outside_workspace(token: str, workspace: Path, home: Path) -> bool:
    raw = token.strip().strip("'\"")
    if not raw or raw in {".", "./"}:
        return False
    # Relative path without .. stays inside workspace by convention.
    if not (
        raw.startswith(("~", "/", "$HOME", "${HOME}"))
        or raw.startswith("../")
        or "/../" in raw
        or raw == ".."
    ):
        # Absolute-looking via $HOME expansion
        if "$HOME" not in raw and "${HOME}" not in raw and not raw.startswith("~"):
            return False
    expanded = raw
    if expanded.startswith("~/"):
        expanded = str(home / expanded[2:])
    elif expanded == "~":
        expanded = str(home)
    else:
        expanded = expanded.replace("${HOME}", str(home)).replace("$HOME", str(home))
    try:
        target = Path(expanded).expanduser()
        if not target.is_absolute():
            target = (workspace / target).resolve()
        else:
            target = target.resolve()
    except OSError:
        target = Path(expanded)
    return not _is_under(target, workspace)


def shell_writes_outside_workspace(command: str, *, workspace: Path, home: Path) -> bool:
    """True when the shell command appears to write outside the workspace."""
    ws = workspace.expanduser().resolve()
    hm = home.expanduser().resolve()
    for pattern in (_REDIRECT_WRITE_RE, _TEE_WRITE_RE, _CP_MV_RE, _TOUCH_MKDIR_RE):
        for match in pattern.finditer(command):
            if _shell_token_looks_outside_workspace(match.group(1), ws, hm):
                return True
    return False


def protected_paths(home: Path, extra_markers: list[str] | None = None) -> list[Path]:
    home = home.expanduser().resolve()
    paths = [home / rel for rel in DEFAULT_PROTECTED_RELATIVE]
    paths.extend(home / rel for rel in AGENT_CONFIG_PROTECTED_RELATIVE)
    for marker in extra_markers or []:
        if marker.startswith(".") or "/" in marker:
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


def _resolve(path: Path) -> Path:
    expanded = path.expanduser()
    try:
        return expanded.resolve()
    except OSError:
        return Path(str(expanded))


def _path_is_protected(path: Path, home: Path, profile: Profile) -> bool:
    resolved = _resolve(path)
    home_r = home.expanduser().resolve()
    # Agent config files: exact file match only (not the whole ~/.claude|~/.codex tree).
    for rel in AGENT_CONFIG_PROTECTED_RELATIVE:
        target = home_r / rel
        try:
            pref = target.resolve()
        except OSError:
            pref = target
        if resolved == pref:
            return True
    for protected in protected_paths(home, profile.sensitive_markers):
        # Skip agent-config entries here — already handled as exact matches.
        try:
            rel = protected.resolve().relative_to(home_r)
            if str(rel).replace("\\", "/") in AGENT_CONFIG_PROTECTED_RELATIVE:
                continue
        except ValueError:
            pass
        try:
            pref = protected.resolve()
        except OSError:
            pref = protected
        if resolved == pref or _is_under(resolved, pref):
            return True
    text = str(resolved)
    for marker in profile.sensitive_markers:
        if marker and marker in text:
            return True
    return False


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

    if action.path:
        target = _resolve(Path(action.path))

        if action.kind in {ActionKind.READ_FILE, ActionKind.WRITE_FILE, ActionKind.OTHER}:
            if _path_is_protected(target, home, prof):
                return Decision(
                    effect=Effect.DENY,
                    reason=f"protected path: {target}",
                    rule_id="fs.protected",
                    evidence=EvidenceKind.INFERRED,
                    permission="deny",
                )
            if target.name == ".env" or target.name.startswith(".env."):
                if not _is_under(target, workspace):
                    return Decision(
                        effect=Effect.DENY,
                        reason="`.env` outside workspace is restricted",
                        rule_id="fs.env_outside_workspace",
                        evidence=EvidenceKind.INFERRED,
                        permission="deny",
                    )
            if action.kind == ActionKind.WRITE_FILE:
                if target.name in LOGIN_RC_NAMES and (
                    target.parent == home or _resolve(target.parent) == home
                ):
                    return Decision(
                        effect=Effect.DENY,
                        reason="login-shell rc files are read-only under Scope",
                        rule_id="fs.login_rc_readonly",
                        evidence=EvidenceKind.INFERRED,
                        permission="deny",
                    )
                # Symlink/hardlink escape: resolved target must stay in workspace.
                if not _is_under(target, workspace):
                    return Decision(
                        effect=Effect.DENY,
                        reason="write outside workspace is restricted",
                        rule_id="fs.write_outside_workspace",
                        evidence=EvidenceKind.INFERRED,
                        permission="deny",
                    )

    if action.kind == ActionKind.SHELL and action.command:
        cmd = action.command
        if SENSITIVE_SHELL_RE.search(cmd):
            return Decision(
                effect=Effect.DENY,
                reason="sensitive path intent in command",
                rule_id="shell.sensitive_path",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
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
        if OBFUSCATED_EXEC_RE.search(cmd):
            return Decision(
                effect=Effect.DENY,
                reason="obfuscated remote/decode execution pattern",
                rule_id="shell.obfuscated_exec",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
        if shell_writes_outside_workspace(cmd, workspace=workspace, home=home):
            if prof.name == ProfileName.AUTONOMOUS:
                # Autonomous: allow but note (no warn effect — logged as allow with reason).
                pass
            else:
                return Decision(
                    effect=Effect.DENY,
                    reason="shell write outside workspace is restricted",
                    rule_id="shell.write_outside_workspace",
                    evidence=EvidenceKind.INFERRED,
                    permission="deny",
                )
        # Strict: still allow/deny only (D015) — no ask. Extra sensitivity already above.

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
