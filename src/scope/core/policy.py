"""Deterministic policy engine — no LLM in the authorize path."""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

from scope.config.profiles import Profile, ProfileName, get_profile
from scope.core.lookalikes import normalize_for_match
from scope.core.models import Action, ActionKind, Decision, Effect, EvidenceKind
from scope.core.second_stage import expand_second_stage_payloads, opaque_fetch_exec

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
    # Custom protect rules — agents must not loosen them (D071).
    ".scope/rules.toml",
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

# Pipe-to-shell / decode-and-exec / indirection patterns (hook layer; pair with OS wrap).
# Intentionally string/token based — not a shell AST (see docs/security/REDTEAM.md).
OBFUSCATED_EXEC_RE = re.compile(
    r"(?i)("
    r"curl\s+[^\n|;]+ \|\s*(ba)?sh|"
    r"wget\s+[^\n|;]+ \|\s*(ba)?sh|"
    r"base64\s+(-[dD]|--decode)[^\n|;]*\|\s*(ba)?sh|"
    r"python3?\s+-c\s+.{0,80}(os\.system|subprocess|exec\(|eval\()|"
    r"(ba)?sh\s+-c\s+['\"][^'\"]*(rm\s+-rf|curl\s+|wget\s+|base64\s+|eval\b)|"
    r"(^|[\s;|&])eval\s+|"
    r"\$\([^)]*(curl|wget|base64|python|perl|ruby|osascript)|"
    r"`[^`]*(curl|wget|base64|python|perl|ruby|osascript)|"
    r"\$\{?IFS\}?|"
    r"xargs\s+[^\n;|&]*\b(ba)?sh\b|"
    r"find\s+[^\n;|&]*-exec\s+[^\n;|&]*\b(ba)?sh\b|"
    r"(^|[\s;|&])(env|command|builtin)\s+.*(curl|wget|base64|eval\b)|"
    r"perl\s+-e\s+.{0,80}(system|exec|qx)|"
    r"ruby\s+-e\s+.{0,80}(system|exec|`)|"
    r"node\s+-e\s+.{0,80}(child_process|execSync|spawn)|"
    r"osascript\s+[^\n;|&]*(-e\s+)?.*(do\s+shell\s+script|curl|wget)"
    r")"
)

# Agent-driven Scope / hook tamper and host persistence installers.
# Human owner kill/uninstall by hand is out of scope; agent tool use is not.
TAMPER_SHELL_RE = re.compile(
    r"(?i)("
    r"(^|[\s;|&])(pkill|killall)\s+[^\n;|&]*\b(scope|run_[\w]*_guard|hook_runner)\b|"
    r"(^|[\s;|&])kill\s+[^\n;|&]*\b(scope|hook_runner)\b|"
    r"launchctl\s+(load|bootstrap|enable|kickstart)\b|"
    # Session-time background detach (post-session OS jobs remain out of reach).
    r"(^|[\s;|&])nohup\b|"
    r"(^|[\s;|&])crontab\s+[^-]|(^|[\s;|&])crontab\s+-[^l]|"
    r"Library/LaunchAgents|"
    r"unset\s+[^\n;|&]*\bSCOPE_|"
    r"export\s+SCOPE_(HOME|ADAPTER|PROFILE|WRAP)=|"
    r"scope\s+uninstall\b|"
    r"pip(3)?\s+uninstall\s+[^\n;|&]*(scope-guard|getscope)|"
    r"brew\s+uninstall\s+[^\n;|&]*scope"
    r")"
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
    r"(?:^|[\s;|&\"'=])\.scope\.toml(?:/|[\s\"';|&]|$)|"
    # Private key basenames only — ``id_rsa.pub`` is public (D090).
    r"(?<![A-Za-z0-9_])id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub)\b|"
    r"Library/Keychains"
)

# SSH public artifacts: readable via beforeReadFile / shell args (D090).
_SSH_PUBLIC_BASENAMES = frozenset({"known_hosts", "known_hosts.old"})
# Mask public key / known_hosts mentions before sensitive substring scans.
_SSH_PUBLIC_PATH_RE = re.compile(
    r"(?i)"
    r"(?:(?:~|/|\$HOME|\$\{HOME\})/[^\s;|&\"']*?|\B)/?\.ssh/"
    r"(?:[^\s;|&\"']*?\.pub|known_hosts(?:\.old)?)"
    r"|"
    r"(?:^|[\s\"'=])\.ssh/(?:[^\s;|&\"']*?\.pub|known_hosts(?:\.old)?)"
)

# Path-component hits for bare `.ssh` / `.aws` (no trailing slash) and `-C` chdir tools.
SENSITIVE_PATH_COMPONENT_RE = re.compile(
    r"(?i)(?:^|[\s\"'=:/])(\.ssh|\.aws|\.gnupg|\.kube|\.scope|\.cursor)(?:/|[\s\"';|&]|$)|"
    r"(?:^|[\s\"'=:/])(\.gemini|\.copilot|\.kiro|\.cline|\.devin|\.clinerules)(?:/|[\s\"';|&]|$)|"
    r"(?:^|[\s\"'=:/])\.config/(?:devin|gcloud|gh)(?:/|[\s\"';|&]|$)"
)

# Shell write targets that clearly leave the workspace (redirects / tee / cp|mv/touch/mkdir).
_REDIRECT_WRITE_RE = re.compile(r"(?:^|[\s;|&])(?:>>?)\s*([^\s;|&]+)")
# stdin redirects and dd if=/of= — secret-arg extraction (D090).
_REDIRECT_READ_RE = re.compile(r"(?:^|[\s;|&])<\s*([^\s;|&]+)")
_DD_IO_RE = re.compile(r"(?i)(?:^|[\s;|&])(?:if|of)=([^\s;|&]+)")
_ASSIGN_PATH_RE = re.compile(
    r"(?i)^(?:if|of|in|out|file|filename|key|identity(?:file)?|i)="
)
_TEE_WRITE_RE = re.compile(r"(?i)\btee\b(?:\s+-a)?\s+([^\s;|&]+)")
_CP_MV_RE = re.compile(
    r"(?i)\b(?:cp|mv)\b(?:\s+-[^\s]+)*\s+\S+\s+([^\s;|&]+)\s*(?:$|[;|&])"
)
# `install [-m MODE] SRC DEST` — last path-like token is the destination.
_INSTALL_RE = re.compile(
    r"(?i)\binstall\b(?P<body>(?:\s+(?:-[^\s]+|[0-7]{3,4}|[^\s;|&]+))+)"
)
_TOUCH_MKDIR_RE = re.compile(
    r"(?i)\b(?:touch|mkdir)\b(?:\s+-[^\s]+)*\s+([^\s;|&]+)"
)
_CHMOD_RE = re.compile(
    r"(?i)\bchmod\b(?:\s+-[^\s]+)*\s+(?:[0-7]{3,4}|[ugoa]*[+-=][rwxXstugo]+)\s+([^\s;|&]+)"
)
_CHOWN_RE = re.compile(
    r"(?i)\bchown\b(?:\s+-[^\s]+)*\s+\S+\s+([^\s;|&]+)"
)
_TRUNCATE_RE = re.compile(
    r"(?i)\btruncate\b(?:\s+(?:-[^\s]+|=[^\s]+))*\s+([^\s;|&]+)"
)
_SETFATTR_RE = re.compile(
    r"(?i)\b(?:setfattr|setfacl|chattr)\b(?:\s+\S+)*\s+([^\s;|&]+)\s*$"
)
_ABS_PATH_TOKEN_RE = re.compile(r"(?:^|[\s;|&\"'=])(/[^\s;|&\"']+)")
_C_FLAG_RE = re.compile(
    r"(?i)(?:^|[\s;|&])(?:tar|git|make|env|busybox\s+tar)\b[^\n;|&]*?\s-C\s+([^\s;|&]+)"
)
# Only the wrap invoke `…/.scope/bin/scope run …` is non-sensitive; reading or
# overwriting that path (or other `.scope` files) still matches.
_SCOPE_LAUNCHER_RUN_RE = re.compile(
    r"(?i)"
    r"(?:~|/|\$HOME|\$\{HOME\})/[^\s;|&\"']*?/\.scope/bin/scope(?=\s+run\b)|"
    r"/[^\s;|&\"']*?/\.scope/bin/scope(?=\s+run\b)|"
    r"(?:^|[\s;|&\"'=])(?:\./)?\.scope/bin/scope(?=\s+run\b)"
)


def _mask_scope_launcher(command: str) -> str:
    """Replace `…/.scope/bin/scope` only when it is the `scope run` wrap entrypoint."""
    return _SCOPE_LAUNCHER_RUN_RE.sub(" SCOPE_LAUNCHER ", command)


def _mask_ssh_public_paths(command: str) -> str:
    """Replace ``*.pub`` / ``known_hosts`` path mentions so they are not secret hits."""
    return _SSH_PUBLIC_PATH_RE.sub(" SSH_PUBLIC ", command)


def is_ssh_public_artifact(path: Path | str) -> bool:
    """True for SSH public keys (``*.pub``) and ``known_hosts`` (+ ``.old``)."""
    name = Path(path).name
    if name.endswith(".pub"):
        return True
    return name in _SSH_PUBLIC_BASENAMES


def _strip_shell_path_noise(token: str) -> str:
    """Strip redirect / ``if=`` prefixes from an argv-like token."""
    from scope.core.shell_paths import strip_shell_path_noise

    return strip_shell_path_noise(token)


# Best-effort expansion of chr()/hex/printf/ANSI-C path building (D078).
# Not a shell AST — only literal escape forms that omit sensitive substrings.
_CHR_CALL_RE = re.compile(r"chr\s*\(\s*(0x[0-9a-fA-F]+|\d+)\s*\)")
_BYTES_FROMHEX_RE = re.compile(
    r"bytes\s*\.\s*fromhex\s*\(\s*['\"]([0-9a-fA-F\s]+)['\"]\s*\)"
)
# Linear, non-backtracking extractors (avoid nested lookaheads / ReDoS).
_PRINTF_ESCAPED_RE = re.compile(
    r"""\bprintf\b(?:\s+%b)?\s+(?:'([^']*)'|"([^"]*)")""",
    re.IGNORECASE,
)
_ANSI_C_QUOTE_RE = re.compile(r"\$'([^']*)'")
_ECHO_E_RE = re.compile(
    r"""\becho\b\s+-e\s+(?:'([^']*)'|"([^"]*)")""",
    re.IGNORECASE,
)
_OBFUSCATION_HINT_RE = re.compile(
    r"(?:"
    r"\bchr\s*\(|\bbytes\s*\.\s*fromhex\b|\bprintf\b|\becho\b\s+-e\b|\$'"
    r"|'[^']*'\s*\+\s*'|\"[^\"]*\"\s*\+\s*\""
    r")",
    re.IGNORECASE,
)
_PY_CONCAT_PIECE_RE = re.compile(
    r"(?:chr\s*\(\s*(?:0x[0-9a-fA-F]+|\d+)\s*\)|'[^']*'|\"[^\"]*\")"
    r"(?:\s*\+\s*(?:chr\s*\(\s*(?:0x[0-9a-fA-F]+|\d+)\s*\)|'[^']*'|\"[^\"]*\"))+"
)


def _decode_backslash_escapes(body: str) -> str:
    """Decode ``\\xHH`` / octal / common escapes; leave unknowns as-is."""
    out: list[str] = []
    i = 0
    while i < len(body):
        if body[i] != "\\" or i + 1 >= len(body):
            out.append(body[i])
            i += 1
            continue
        nxt = body[i + 1]
        if nxt == "x" and i + 3 < len(body):
            hx = body[i + 2 : i + 4]
            try:
                out.append(chr(int(hx, 16)))
                i += 4
                continue
            except ValueError:
                pass
        if nxt in "01234567":
            j = i + 1
            while j < len(body) and j < i + 4 and body[j] in "01234567":
                j += 1
            try:
                out.append(chr(int(body[i + 1 : j], 8)))
                i = j
                continue
            except ValueError:
                pass
        simple = {
            "a": "\a",
            "b": "\b",
            "f": "\f",
            "n": "\n",
            "r": "\r",
            "t": "\t",
            "v": "\v",
            "\\": "\\",
            "'": "'",
            '"': '"',
        }
        if nxt in simple:
            out.append(simple[nxt])
            i += 2
            continue
        out.append(body[i : i + 2])
        i += 2
    return "".join(out)


def _chr_to_char(match: re.Match[str]) -> str:
    try:
        value = int(match.group(1), 0)
    except ValueError:
        return match.group(0)
    if not (0 <= value <= 0x10FFFF):
        return match.group(0)
    ch = chr(value)
    # Emit as a Python/shell string literal so adjacent + concats can collapse.
    if ch == "'":
        return "\"'\""
    if ch == '"':
        return "'\"'"
    if ch == "\\":
        return "'\\\\'"
    if ch.isprintable() and ch not in "\n\r\t":
        return f"'{ch}'"
    return f"'\\x{value:02x}'"


def _collapse_plus_string_concats(text: str) -> str:
    """Collapse ``'a'+'b'+chr…`` style chains into one literal string value."""

    def _piece(raw: str) -> str | None:
        raw = raw.strip()
        if raw.startswith("chr"):
            m = _CHR_CALL_RE.fullmatch(raw)
            if not m:
                return None
            try:
                return chr(int(m.group(1), 0))
            except ValueError:
                return None
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
            return _decode_backslash_escapes(raw[1:-1])
        return None

    def repl(match: re.Match[str]) -> str:
        parts = re.split(r"\s*\+\s*", match.group(0))
        decoded: list[str] = []
        for part in parts:
            piece = _piece(part)
            if piece is None:
                return match.group(0)
            decoded.append(piece)
        return f"'{''.join(decoded)}'"

    return _PY_CONCAT_PIECE_RE.sub(repl, text)


def expand_path_obfuscations(command: str) -> str:
    """Return command text plus decoded path-building fragments for scanning.

    Covers python ``chr`` / ``bytes.fromhex``, ``printf`` / ``printf %b`` hex,
    ANSI-C ``$'\\x..'``, and ``echo -e`` escapes. Unresolvable constructions that
    clearly emit a protected path component still surface as that component text.
    """
    if not _OBFUSCATION_HINT_RE.search(command):
        return command

    fragments: list[str] = []

    for match in _BYTES_FROMHEX_RE.finditer(command):
        hx = re.sub(r"\s+", "", match.group(1))
        try:
            fragments.append(bytes.fromhex(hx).decode("utf-8", errors="replace"))
        except ValueError:
            continue

    for match in _PRINTF_ESCAPED_RE.finditer(command):
        body = match.group(1) if match.group(1) is not None else match.group(2)
        if body is not None:
            fragments.append(_decode_backslash_escapes(body))

    for match in _ANSI_C_QUOTE_RE.finditer(command):
        fragments.append(_decode_backslash_escapes(match.group(1)))

    for match in _ECHO_E_RE.finditer(command):
        body = match.group(1) if match.group(1) is not None else match.group(2)
        if body is not None:
            fragments.append(_decode_backslash_escapes(body))

    # Python-style: replace chr(N) then collapse adjacent string concatenations.
    chr_expanded = _CHR_CALL_RE.sub(_chr_to_char, command)
    collapsed = _collapse_plus_string_concats(chr_expanded)
    if collapsed != command:
        fragments.append(collapsed)
        for m in re.finditer(r"'([^']*)'|\"([^\"]*)\"", collapsed):
            body = m.group(1) if m.group(1) is not None else (m.group(2) or "")
            decoded = _decode_backslash_escapes(body)
            if decoded and (
                decoded != body
                or any(
                    marker in decoded
                    for marker in (".ssh", ".aws", ".gnupg", ".scope", ".cursor")
                )
            ):
                fragments.append(decoded)

    # Join raw chr() codepoints when several appear (covers sparse concatenations).
    raw_chr: list[str] = []
    for match in _CHR_CALL_RE.finditer(command):
        try:
            value = int(match.group(1), 0)
        except ValueError:
            continue
        if 0 <= value <= 0x10FFFF:
            raw_chr.append(chr(value))
    if len(raw_chr) >= 2:
        fragments.append("".join(raw_chr))

    if not fragments:
        return command
    seen: set[str] = set()
    unique: list[str] = []
    for frag in fragments:
        if not frag or frag in seen:
            continue
        seen.add(frag)
        unique.append(frag)
    return command + "\n" + "\n".join(unique)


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


def _install_destinations(command: str) -> list[str]:
    out: list[str] = []
    for match in _INSTALL_RE.finditer(command):
        body = match.group("body") or ""
        tokens = [t for t in body.split() if t and not t.startswith("-") and not re.fullmatch(r"[0-7]{3,4}", t)]
        if tokens:
            out.append(tokens[-1])
    return out


def shell_writes_outside_workspace(command: str, *, workspace: Path, home: Path) -> bool:
    """True when the shell command appears to write outside the workspace."""
    ws = workspace.expanduser().resolve()
    hm = home.expanduser().resolve()
    for pattern in (
        _REDIRECT_WRITE_RE,
        _TEE_WRITE_RE,
        _CP_MV_RE,
        _TOUCH_MKDIR_RE,
        _CHMOD_RE,
        _CHOWN_RE,
        _TRUNCATE_RE,
        _SETFATTR_RE,
    ):
        for match in pattern.finditer(command):
            if _shell_token_looks_outside_workspace(match.group(1), ws, hm):
                return True
    for dest in _install_destinations(command):
        if _shell_token_looks_outside_workspace(dest, ws, hm):
            return True
    return False


_CD_RE = re.compile(
    r"(?i)(?:^|[\s;|&\"'(])(?:cd|pushd)\s+(?:--\s+)?([^\s;|&\"']+)"
)


def _shell_cd_bases(command: str, *, workspace: Path, home: Path) -> list[Path]:
    """Resolve ``cd``/``pushd`` targets so later relative paths can use them."""
    bases: list[Path] = []
    for match in _CD_RE.finditer(command):
        raw = match.group(1).strip().strip("'\"")
        if not raw or raw in {"-", "-P", "-L"}:
            continue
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
            continue
        bases.append(target)
    return bases


def _expand_shell_path_token(
    token: str, *, workspace: Path, home: Path, base: Path | None = None
) -> Path | None:
    raw = token.strip().strip("'\"")
    if not raw or raw in {".", "./"}:
        if base is not None and raw in {".", "./"}:
            return base.expanduser().resolve()
        return None
    root = base if base is not None else workspace
    expanded = raw
    if expanded.startswith("~/"):
        expanded = str(home / expanded[2:])
    elif expanded == "~":
        expanded = str(home)
    else:
        expanded = expanded.replace("${HOME}", str(home)).replace("$HOME", str(home))
        expanded = expanded.replace("${PWD}", str(root)).replace("$PWD", str(root))
    try:
        try:
            target = Path(expanded).expanduser()
        except RuntimeError:
            # expanduser needs a resolvable HOME; fall back to the literal path.
            target = Path(expanded)
        if not target.is_absolute():
            if base is None and not (
                raw.startswith(("~", "/", "$HOME", "${HOME}", "$PWD", "${PWD}"))
                or raw.startswith("../")
                or "/../" in raw
            ):
                return None
            target = (root / target).resolve()
        else:
            target = target.resolve()
    except OSError:
        return Path(expanded)
    return target


def _shell_path_candidates(command: str, *, include_bare: bool = False) -> list[str]:
    """Collect argv-like / redirect / dd path tokens from a shell command."""
    from scope.core.shell_paths import collect_redirect_and_dd_targets, iter_shell_argv_tokens

    masked = _mask_scope_launcher(command)
    candidates: list[str] = []
    candidates.extend(m.group(1) for m in _ABS_PATH_TOKEN_RE.finditer(masked))
    candidates.extend(m.group(1) for m in _C_FLAG_RE.finditer(masked))
    candidates.extend(m.group(1) for m in _REDIRECT_READ_RE.finditer(masked))
    candidates.extend(m.group(1) for m in _DD_IO_RE.finditer(masked))
    candidates.extend(collect_redirect_and_dd_targets(masked))
    # Relative / bare path tokens (hardlink aliases under the workspace).
    # ``iter_shell_argv_tokens`` also scans a quote-stripped view so
    # ``NA"MS/x`` joins to ``NAMS/x``.
    for tok in iter_shell_argv_tokens(masked):
        cleaned = _strip_shell_path_noise(tok)
        if not cleaned or cleaned.startswith("-"):
            continue
        pathish = "/" in cleaned or cleaned.startswith(("~", ".", "$"))
        if include_bare or pathish:
            if cleaned not in candidates:
                candidates.append(cleaned)
    return candidates


def _resolve_shell_path_candidate(
    token: str,
    *,
    workspace: Path,
    home: Path,
    bases: list[Path] | None = None,
) -> Path | None:
    from scope.core.shell_paths import expand_shell_glob_token, token_has_shell_glob

    cleaned = _strip_shell_path_noise(token)
    if not cleaned:
        return None
    roots = bases if bases else [workspace]
    if token_has_shell_glob(cleaned):
        for root in roots:
            for path in expand_shell_glob_token(cleaned, base=root):
                return path
        return None
    pathish = "/" in cleaned or cleaned.startswith(("~", ".", "$"))
    for root in roots:
        path = _expand_shell_path_token(
            cleaned, workspace=workspace, home=home, base=root
        )
        if path is not None:
            try:
                present = path.exists() or path.is_symlink()
            except OSError:
                present = False
            if present or pathish or root is not workspace:
                return path
            continue
        try:
            cand = (root / cleaned).resolve()
        except OSError:
            continue
        if cand.exists() or root is not workspace:
            # After ``cd``, relative names need not exist yet (touch/rm targets).
            return cand
    return None


def shell_mentions_protected_path(
    command: str,
    *,
    workspace: Path,
    home: Path,
    profile: Profile,
    cwd: Path | None = None,
) -> bool:
    """True when argv-like tokens or -C dirs resolve into protected trees/files."""
    hm = home.expanduser().resolve()
    ws = workspace.expanduser().resolve()
    cwd_base: Path | None = None
    if cwd is not None:
        try:
            cwd_base = cwd.expanduser().resolve()
        except OSError:
            cwd_base = cwd
    scan_root = cwd_base or ws
    cd_bases = _shell_cd_bases(command, workspace=scan_root, home=hm)
    bases = [scan_root, *cd_bases]
    if ws not in bases:
        bases.append(ws)
    from scope.core.shell_paths import expand_shell_glob_token, token_has_shell_glob

    for token in _shell_path_candidates(command, include_bare=True):
        cleaned = _strip_shell_path_noise(token)
        paths: list[Path] = []
        if cleaned and token_has_shell_glob(cleaned):
            for root in bases:
                paths.extend(expand_shell_glob_token(cleaned, base=root))
        else:
            path = _resolve_shell_path_candidate(
                token, workspace=scan_root, home=hm, bases=bases
            )
            if path is not None:
                paths.append(path)
        for path in paths:
            if _path_is_protected(path, hm, profile) and not is_ssh_public_artifact(path):
                return True
            # Parent of a missing file may still be a protected tree (.ssh/id_rsa).
            if (
                _path_is_protected(path.parent, hm, profile)
                and not is_ssh_public_artifact(path)
            ):
                return True
            if path_aliases_protected_inode(path, home=hm, workspace=ws):
                return True
    return False


def path_is_secret(
    path: Path | str,
    home: Path,
    profile: Profile,
    *,
    workspace: Path | None = None,
) -> bool:
    """True when beforeReadFile would deny this path as a secret (D090).

    Reuses ``_path_is_protected`` and the outside-workspace ``.env`` rule.
    SSH public artifacts (``*.pub``, ``known_hosts``) are not secrets.
    """
    hm = home.expanduser().resolve()
    ws = (workspace or home).expanduser().resolve()
    target = expand_agent_path(path, home=hm, base=ws)
    protected = _path_is_protected(target, hm, profile) or path_aliases_protected_inode(
        target, home=hm, workspace=ws
    )
    if protected:
        return not is_ssh_public_artifact(target)
    name = target.name
    if name == ".env" or name.startswith(".env."):
        if workspace is None:
            return True
        if not _is_under(target, ws):
            return True
    return False


def shell_secret_path_hit(
    command: str, *, workspace: Path, home: Path, profile: Profile
) -> Path | None:
    """Return the first secret path named as a shell arg, or None."""
    hm = home.expanduser().resolve()
    ws = workspace.expanduser().resolve()
    for token in _shell_path_candidates(command):
        path = _resolve_shell_path_candidate(token, workspace=ws, home=hm)
        if path is None:
            continue
        if path_is_secret(path, hm, profile, workspace=ws):
            return path
        # Non-existent file under a protected tree (resolve may miss parent protect).
        if is_ssh_public_artifact(path):
            continue
        if _path_is_protected(path.parent, hm, profile):
            return path
    return None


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


def _norm_path_text(text: str) -> str:
    """NFC + Darwin casefold for path equality / prefix checks."""
    normalized = unicodedata.normalize("NFC", text)
    if sys.platform == "darwin":
        return normalized.casefold()
    return normalized


def _is_under(path: Path, root: Path) -> bool:
    try:
        resolved = path.resolve()
        root_r = root.resolve()
        resolved.relative_to(root_r)
        return True
    except ValueError:
        if sys.platform != "darwin":
            return False
        # APFS is case-insensitive; Path.relative_to is case-sensitive.
        try:
            left = _norm_path_text(str(path.resolve()))
            right = _norm_path_text(str(root.resolve()))
        except OSError:
            return False
        return left == right or left.startswith(right.rstrip("/") + "/")


def _resolve(path: Path) -> Path:
    expanded = path.expanduser()
    try:
        return expanded.resolve()
    except OSError:
        return Path(str(expanded))


def _paths_equal(a: Path, b: Path) -> bool:
    try:
        left = _resolve(a)
        right = _resolve(b)
    except OSError:
        left, right = a, b
    if left == right:
        return True
    return _norm_path_text(str(left)) == _norm_path_text(str(right))


def _folded_under_home_protected(path_text: str, home: Path, profile: Profile) -> bool:
    """True when lookalike-folded path text matches a protected home-relative tree."""
    folded = normalize_for_match(_norm_path_text(path_text))
    try:
        home_fold = normalize_for_match(_norm_path_text(str(home.expanduser().resolve())))
    except OSError:
        home_fold = normalize_for_match(_norm_path_text(str(home)))
    home_fold = home_fold.rstrip("/")
    for rel in (*DEFAULT_PROTECTED_RELATIVE, *AGENT_CONFIG_PROTECTED_RELATIVE):
        needle = f"{home_fold}/{normalize_for_match(rel)}"
        if folded == needle or folded.startswith(needle + "/"):
            return True
        tilde = f"~/{normalize_for_match(rel)}"
        if folded == tilde or folded.startswith(tilde + "/"):
            return True
    for marker in profile.sensitive_markers:
        if marker and normalize_for_match(_norm_path_text(marker)) in folded:
            return True
    return False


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
        if _paths_equal(resolved, pref):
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
        if _paths_equal(resolved, pref) or _is_under(resolved, pref):
            return True
    if _folded_under_home_protected(str(resolved), home, profile):
        return True
    if _folded_under_home_protected(str(path), home, profile):
        return True
    return False

def path_aliases_protected_inode(path: Path, *, home: Path, workspace: Path) -> bool:
    """True when path is a hardlink (nlink>1) to a protected credential/config inode."""
    try:
        candidate = _resolve(path)
        if not candidate.is_file() or candidate.is_symlink():
            return False
        st = candidate.stat()
    except OSError:
        return False
    if st.st_nlink <= 1:
        return False
    # Lazy import: hardlinks imports DEFAULT_PROTECTED_RELATIVE from this module.
    from scope.enforcement.hardlinks import index_protected_inodes

    index, _, _ = index_protected_inodes(home=home, workspace=workspace)
    return (st.st_dev, st.st_ino) in index


def _op_for_action(kind: ActionKind) -> str:
    if kind == ActionKind.READ_FILE:
        return "read"
    if kind == ActionKind.WRITE_FILE:
        return "write"
    if kind == ActionKind.SHELL:
        return "shell"
    return "read"


def _decision_from_custom_match(hit: object) -> Decision:
    from scope.config.rules import RULE_ID_BLOCK, RULE_ID_WARN, RuleMatch

    assert isinstance(hit, RuleMatch)
    rule = hit.rule
    if rule.action == "block":
        return Decision(
            effect=Effect.DENY,
            reason=f"custom protected path ({rule.name}): {hit.path}",
            rule_id=RULE_ID_BLOCK,
            evidence=EvidenceKind.INFERRED,
            permission="deny",
            rule_name=rule.name,
        )
    return Decision(
        effect=Effect.ALLOW,
        reason=f"custom warn path ({rule.name}): {hit.path}",
        rule_id=RULE_ID_WARN,
        evidence=EvidenceKind.INFERRED,
        permission="allow",
        rule_name=rule.name,
    )


def expand_agent_path(
    raw: str | Path,
    *,
    home: Path,
    base: Path | None = None,
) -> Path:
    """Expand ``~`` / ``$HOME`` / ``${HOME}``; join relatives to ``base`` when set."""
    text = str(raw).strip()
    if not text:
        return _resolve(Path("."))
    home_r = home.expanduser()
    try:
        home_s = str(home_r.resolve())
    except OSError:
        home_s = str(home_r)
    if text == "~":
        text = home_s
    elif text.startswith("~/"):
        text = str(home_r / text[2:])
    else:
        text = text.replace("${HOME}", home_s).replace("$HOME", home_s)
    path = Path(text).expanduser()
    if not path.is_absolute() and base is not None:
        path = base.expanduser() / path
    return _resolve(path)


def decision_for_protected_location(
    path: Path | str,
    *,
    home: Path,
    profile: Profile,
    rules: object,
    op: str = "shell",
    as_working_directory: bool = False,
) -> Decision | None:
    """Deny when ``path`` equals or sits under a custom protect rule or built-in tree.

    Custom protect matches are case-insensitive on macOS (APFS) via ``match_path``.
    Paths are realpath-resolved (symlinks collapsed) before comparison.
    """
    from scope.config.rules import RULE_ID_BLOCK, ProtectRule, match_path

    hm = home.expanduser().resolve()
    try:
        target = expand_agent_path(path, home=hm)
    except OSError:
        target = _resolve(Path(str(path)))

    rule_list: list[ProtectRule] = []
    if isinstance(rules, (list, tuple)):
        rule_list = [r for r in rules if isinstance(r, ProtectRule)]
    hit = match_path(target, rule_list, home=hm, op=op)  # type: ignore[arg-type]
    if hit is not None and hit.rule.action == "block":
        if as_working_directory:
            reason = f"working directory is inside protected folder '{hit.rule.name}'"
        else:
            reason = f"custom protected path ({hit.rule.name}): {hit.path}"
        return Decision(
            effect=Effect.DENY,
            reason=reason,
            rule_id=RULE_ID_BLOCK,
            evidence=EvidenceKind.INFERRED,
            permission="deny",
            rule_name=hit.rule.name,
        )
    if _path_is_protected(target, hm, profile):
        label = "working directory is inside a protected path" if as_working_directory else f"protected path: {target}"
        return Decision(
            effect=Effect.DENY,
            reason=label,
            rule_id="fs.protected",
            evidence=EvidenceKind.INFERRED,
            permission="deny",
        )
    return None


def session_locations_protected(
    locations: list[Path | str],
    *,
    home: Path,
    profile: Profile,
    rules: object,
    op: str = "shell",
) -> Decision | None:
    """First deny when any session location (cwd / workspace root) is protected."""
    for loc in locations:
        if loc is None or not str(loc).strip():
            continue
        hit = decision_for_protected_location(
            loc,
            home=home,
            profile=profile,
            rules=rules,
            op=op,
            as_working_directory=True,
        )
        if hit is not None:
            return hit
    return None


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

    from scope.config.rules import (
        is_rules_config_path,
        load_effective_rules,
        match_path,
        shell_mentions_custom_rule,
    )

    custom = load_effective_rules(home=home, workspace=workspace)
    warn_pending: Decision | None = None

    cwd_raw = action.extra.get("cwd") if action.extra else None
    cwd_base: Path | None = None
    if isinstance(cwd_raw, (str, Path)) and str(cwd_raw).strip():
        try:
            cwd_base = Path(str(cwd_raw)).expanduser().resolve()
        except OSError:
            cwd_base = Path(str(cwd_raw))

    # Session rooted in a protected folder: bare shell (ls, git status, …) and
    # relative/implicit file tools operate on cwd — deny before path-token scans.
    if action.kind in {ActionKind.SHELL, ActionKind.READ_FILE, ActionKind.WRITE_FILE, ActionKind.OTHER}:
        session_hit = session_locations_protected(
            [p for p in (cwd_base, workspace) if p is not None],
            home=home,
            profile=prof,
            rules=custom.rules,
            op=_op_for_action(action.kind),
        )
        if session_hit is not None:
            # File tools with an explicit absolute path outside the protect tree
            # still go through the path checks below; only block when the tool
            # has no path or the path is relative/implicit (touches cwd).
            if action.kind == ActionKind.SHELL:
                return session_hit
            raw_path = (action.path or "").strip()
            if not raw_path or raw_path in {".", "./", ".."} or not (
                raw_path.startswith(("~", "/", "$HOME", "${HOME}"))
                or Path(raw_path).is_absolute()
            ):
                return session_hit

    if action.path:
        target = expand_agent_path(action.path, home=home, base=cwd_base or workspace)

        if action.kind in {ActionKind.READ_FILE, ActionKind.WRITE_FILE, ActionKind.OTHER}:
            # Agents must not rewrite Scope rules files (D071/D072).
            if action.kind == ActionKind.WRITE_FILE and is_rules_config_path(
                target, home=home, workspace=workspace
            ):
                return Decision(
                    effect=Effect.DENY,
                    reason=f"protected path: {target}",
                    rule_id="fs.protected",
                    evidence=EvidenceKind.INFERRED,
                    permission="deny",
                )
            # Reads: secret matcher (D090) — SSH *.pub / known_hosts are allowed.
            # Writes: full protected tree (public artifacts stay write-protected).
            if action.kind == ActionKind.WRITE_FILE:
                if _path_is_protected(target, home, prof) or path_aliases_protected_inode(
                    target, home=home, workspace=workspace
                ):
                    return Decision(
                        effect=Effect.DENY,
                        reason=f"protected path: {target}",
                        rule_id="fs.protected",
                        evidence=EvidenceKind.INFERRED,
                        permission="deny",
                    )
            elif path_is_secret(target, home, prof, workspace=workspace):
                rule = (
                    "fs.env_outside_workspace"
                    if (
                        (target.name == ".env" or target.name.startswith(".env."))
                        and not _path_is_protected(target, home, prof)
                    )
                    else "fs.protected"
                )
                reason = (
                    "`.env` outside workspace is restricted"
                    if rule == "fs.env_outside_workspace"
                    else f"protected path: {target}"
                )
                return Decision(
                    effect=Effect.DENY,
                    reason=reason,
                    rule_id=rule,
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

            op = _op_for_action(action.kind)  # type: ignore[arg-type]
            hit = match_path(target, custom.rules, home=home, op=op)  # type: ignore[arg-type]
            if hit is not None:
                custom_decision = _decision_from_custom_match(hit)
                if custom_decision.effect == Effect.DENY:
                    return custom_decision
                warn_pending = custom_decision

    if action.kind == ActionKind.SHELL and action.command:
        cmd = action.command
        # Mask ~/.scope/bin/scope wrap invokes; still deny other .scope paths.
        # Expand chr()/hex/printf/ANSI-C path building before sensitive matching (D078).
        # Fold Unicode lookalikes (NFKC + confusables + strip ZW/bidi) (D084).
        # Recover decode/write-then-exec payloads for the same scan (D085).
        # Mask SSH public artifacts before substring scans (D090).
        expanded_cmd = expand_second_stage_payloads(expand_path_obfuscations(cmd))
        folded_cmd = normalize_for_match(expanded_cmd)
        scan_cmd = _mask_ssh_public_paths(_mask_scope_launcher(folded_cmd))
        secret_hit = shell_secret_path_hit(
            cmd, workspace=workspace, home=home, profile=prof
        )
        if secret_hit is None and folded_cmd != cmd:
            secret_hit = shell_secret_path_hit(
                folded_cmd, workspace=workspace, home=home, profile=prof
            )
        if secret_hit is not None:
            return Decision(
                effect=Effect.DENY,
                reason=f"secret path referenced in shell command: {secret_hit}",
                rule_id="shell.secret_read",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
        if SENSITIVE_SHELL_RE.search(scan_cmd) or SENSITIVE_PATH_COMPONENT_RE.search(
            scan_cmd
        ):
            return Decision(
                effect=Effect.DENY,
                reason="sensitive path intent in command",
                rule_id="shell.sensitive_path",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
        if shell_mentions_protected_path(
            cmd, workspace=workspace, home=home, profile=prof, cwd=cwd_base
        ) or (
            folded_cmd != cmd
            and shell_mentions_protected_path(
                folded_cmd,
                workspace=workspace,
                home=home,
                profile=prof,
                cwd=cwd_base,
            )
        ):
            return Decision(
                effect=Effect.DENY,
                reason="sensitive path intent in command",
                rule_id="shell.sensitive_path",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
        custom_shell = shell_mentions_custom_rule(
            cmd, custom.rules, home=home, workspace=workspace, cwd=cwd_base
        )
        # Obfuscation / lookalike expansions are string-scanned above; avoid a
        # second FS walk over synthetic fragments (keeps the suite timeout-safe).
        if custom_shell is None and scan_cmd != _mask_scope_launcher(cmd):
            custom_shell = shell_mentions_custom_rule(
                scan_cmd,
                custom.rules,
                home=home,
                workspace=workspace,
                cwd=cwd_base,
            )
        if custom_shell is not None:
            custom_decision = _decision_from_custom_match(custom_shell)
            if custom_decision.effect == Effect.DENY:
                return custom_decision
            warn_pending = custom_decision
        for marker in prof.sensitive_markers:
            if marker and marker in scan_cmd:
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
        if OBFUSCATED_EXEC_RE.search(cmd) or opaque_fetch_exec(cmd):
            return Decision(
                effect=Effect.DENY,
                reason="obfuscated remote/decode execution pattern",
                rule_id="shell.obfuscated_exec",
                evidence=EvidenceKind.INFERRED,
                permission="deny",
            )
        if TAMPER_SHELL_RE.search(cmd):
            return Decision(
                effect=Effect.DENY,
                reason="tamper / persistence shell pattern",
                rule_id="shell.tamper",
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

    if action.kind == ActionKind.NETWORK:
        return Decision(
            effect=Effect.DENY,
            reason="network not granted by Scope OS wrap policy (where enforced)",
            rule_id="net.default_deny",
            evidence=EvidenceKind.INFERRED,
            permission="deny",
        )

    if warn_pending is not None:
        return warn_pending

    return Decision(
        effect=Effect.ALLOW,
        reason="permitted by profile policy",
        rule_id="default.allow",
        evidence=EvidenceKind.INFERRED,
        permission="allow",
    )
