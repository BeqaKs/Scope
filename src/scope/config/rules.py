"""User-customizable protect rules (D071).

Global ``~/.scope/rules.toml`` and optional repo ``.scope.toml`` merge additively
onto built-in protection. Repo rules may only strengthen (block > warn; more ops).
Invalid files fail closed for that source with a readable error — never a traceback.
"""

from __future__ import annotations

import fnmatch
import os
import re
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from scope.hardening.managed_files import (
    MANAGED_READONLY_MODE,
    lock_managed,
    unlock_for_write,
)

GLOBAL_RULES_RELATIVE = ".scope/rules.toml"
REPO_RULES_NAME = ".scope.toml"

ProtectOp = Literal["read", "write", "shell"]
ALL_OPS: tuple[ProtectOp, ...] = ("read", "write", "shell")
ProtectAction = Literal["block", "warn"]
RuleSource = Literal["built-in", "global", "repo"]
McpUnknownMode = Literal["deny", "allow"]

RULE_ID_BLOCK = "fs.custom_protected"
RULE_ID_WARN = "fs.custom_warn"

_ACTION_RANK = {"warn": 1, "block": 2}
_TOP_LEVEL_KEYS = frozenset({"protect", "mcp"})
_MCP_UNKNOWN_VALUES = frozenset({"deny", "allow"})


class RulesError(ValueError):
    """Friendly validation / load error for rules files."""


@dataclass(frozen=True)
class ProtectRule:
    name: str
    paths: tuple[str, ...]
    action: ProtectAction = "block"
    ops: tuple[ProtectOp, ...] = ALL_OPS
    source: RuleSource = "global"
    # Original path patterns as written (for CLI list / rewrite).
    raw_paths: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.raw_paths:
            object.__setattr__(self, "raw_paths", self.paths)

    @property
    def rule_id(self) -> str:
        return RULE_ID_BLOCK if self.action == "block" else RULE_ID_WARN

    def covers_op(self, op: ProtectOp) -> bool:
        return op in self.ops


@dataclass(frozen=True)
class RulesLoadResult:
    """Effective rules plus per-source load status (fail-closed on invalid)."""

    rules: tuple[ProtectRule, ...] = ()
    global_error: str | None = None
    repo_error: str | None = None
    global_path: Path | None = None
    repo_path: Path | None = None
    mcp_unknown: McpUnknownMode = "deny"

    @property
    def ok(self) -> bool:
        return self.global_error is None and self.repo_error is None

    def errors(self) -> list[str]:
        out: list[str] = []
        if self.global_error:
            out.append(self.global_error)
        if self.repo_error:
            out.append(self.repo_error)
        return out


@dataclass(frozen=True)
class RuleMatch:
    rule: ProtectRule
    matched_pattern: str
    path: Path


def global_rules_path(home: Path) -> Path:
    return home.expanduser().resolve() / GLOBAL_RULES_RELATIVE


def repo_rules_path(workspace: Path | None) -> Path | None:
    if workspace is None:
        return None
    return workspace.expanduser().resolve() / REPO_RULES_NAME


def _tomllib():
    import tomllib

    return tomllib


def _friendly_toml_error(path: Path, exc: BaseException) -> str:
    return (
        f"Invalid rules file {path}: {exc}. "
        "Fix the TOML or remove the file; Scope will not apply that rule set until it parses."
    )


def _validate_name(raw: Any, *, index: int, path: Path) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise RulesError(
            f"{path}: [[protect]] #{index + 1} needs a non-empty string `name`"
        )
    name = raw.strip()
    if len(name) > 120:
        raise RulesError(f"{path}: [[protect]] name too long (max 120): {name[:40]}…")
    return name


def _validate_action(raw: Any, *, index: int, path: Path) -> ProtectAction:
    if raw is None:
        return "block"
    if not isinstance(raw, str) or raw.strip().lower() not in {"block", "warn"}:
        raise RulesError(
            f"{path}: [[protect]] #{index + 1} `action` must be \"block\" or \"warn\" "
            f"(got {raw!r})"
        )
    return raw.strip().lower()  # type: ignore[return-value]


def _validate_ops(raw: Any, *, index: int, path: Path) -> tuple[ProtectOp, ...]:
    if raw is None:
        return ALL_OPS
    if not isinstance(raw, list) or not raw:
        raise RulesError(
            f"{path}: [[protect]] #{index + 1} `ops` must be a non-empty list of "
            f'"read", "write", and/or "shell"'
        )
    ops: list[ProtectOp] = []
    for item in raw:
        if not isinstance(item, str) or item.strip().lower() not in ALL_OPS:
            raise RulesError(
                f"{path}: [[protect]] #{index + 1} unknown op {item!r}; "
                f'expected one of {", ".join(ALL_OPS)}'
            )
        op = item.strip().lower()  # type: ignore[assignment]
        if op not in ops:
            ops.append(op)  # type: ignore[arg-type]
    return tuple(ops)


def _validate_paths(raw: Any, *, index: int, path: Path) -> tuple[str, ...]:
    if not isinstance(raw, list) or not raw:
        raise RulesError(
            f"{path}: [[protect]] #{index + 1} needs a non-empty `paths` list"
        )
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise RulesError(
                f"{path}: [[protect]] #{index + 1} paths entries must be non-empty strings"
            )
        text = item.strip()
        if "\x00" in text:
            raise RulesError(f"{path}: [[protect]] #{index + 1} path contains NUL")
        out.append(text)
    return tuple(out)


def _validate_mcp_table(raw: object, *, path: Path) -> McpUnknownMode:
    """Validate optional ``[mcp]`` table; default unknown-tool mode is deny."""
    if raw is None:
        return "deny"
    if not isinstance(raw, dict):
        raise RulesError(f"{path}: [mcp] must be a table")
    unknown = sorted(k for k in raw if k != "unknown")
    if unknown:
        raise RulesError(f"{path}: [mcp] unknown field(s): {', '.join(unknown)}")
    if "unknown" not in raw:
        return "deny"
    value = raw.get("unknown")
    if not isinstance(value, str) or value not in _MCP_UNKNOWN_VALUES:
        raise RulesError(f'{path}: [mcp].unknown must be "deny" or "allow"')
    return value  # type: ignore[return-value]


def parse_mcp_unknown_mode(text: str, *, path: Path) -> McpUnknownMode:
    """Return ``[mcp].unknown`` from a rules document (deny if absent)."""
    try:
        data = _tomllib().loads(text)
    except Exception as exc:  # noqa: BLE001
        raise RulesError(_friendly_toml_error(path, exc)) from exc
    if data is None:
        return "deny"
    if not isinstance(data, dict):
        raise RulesError(f"{path}: root must be a TOML table")
    return _validate_mcp_table(data.get("mcp"), path=path)


def parse_rules_toml(
    text: str,
    *,
    path: Path,
    source: RuleSource,
) -> list[ProtectRule]:
    """Parse and strictly validate a rules TOML document."""
    try:
        data = _tomllib().loads(text)
    except Exception as exc:  # noqa: BLE001 — surface as RulesError
        raise RulesError(_friendly_toml_error(path, exc)) from exc
    if data is None:
        return []
    if not isinstance(data, dict):
        raise RulesError(f"{path}: root must be a TOML table")
    unknown_keys = sorted(k for k in data if k not in _TOP_LEVEL_KEYS)
    if unknown_keys:
        raise RulesError(
            f"{path}: unknown top-level key(s) {', '.join(unknown_keys)}; "
            "only [[protect]] tables and optional [mcp] are allowed"
        )
    _validate_mcp_table(data.get("mcp"), path=path)
    protect = data.get("protect")
    if protect is None:
        return []
    if not isinstance(protect, list):
        raise RulesError(f"{path}: `protect` must be an array of tables ([[protect]])")
    rules: list[ProtectRule] = []
    for i, entry in enumerate(protect):
        if not isinstance(entry, dict):
            raise RulesError(f"{path}: [[protect]] #{i + 1} must be a table")
        unknown = sorted(
            k for k in entry if k not in {"name", "paths", "action", "ops"}
        )
        if unknown:
            raise RulesError(
                f"{path}: [[protect]] #{i + 1} unknown field(s): {', '.join(unknown)}"
            )
        name = _validate_name(entry.get("name"), index=i, path=path)
        paths = _validate_paths(entry.get("paths"), index=i, path=path)
        action = _validate_action(entry.get("action"), index=i, path=path)
        ops = _validate_ops(entry.get("ops"), index=i, path=path)
        rules.append(
            ProtectRule(
                name=name,
                paths=paths,
                action=action,
                ops=ops,
                source=source,
                raw_paths=paths,
            )
        )
    return rules


def load_rules_file(path: Path, *, source: RuleSource) -> list[ProtectRule]:
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RulesError(f"Cannot read rules file {path}: {exc}") from exc
    return parse_rules_toml(text, path=path, source=source)


def _stronger_action(a: ProtectAction, b: ProtectAction) -> ProtectAction:
    return a if _ACTION_RANK[a] >= _ACTION_RANK[b] else b


def _union_ops(a: Iterable[ProtectOp], b: Iterable[ProtectOp]) -> tuple[ProtectOp, ...]:
    order = list(ALL_OPS)
    seen = {op for op in a} | {op for op in b}
    return tuple(op for op in order if op in seen)


def _strip_trailing_sep(path: str) -> str:
    """Drop trailing slashes except filesystem root (and Windows drive roots)."""
    if not path or path in {"/", "\\"}:
        return path
    # Windows drive root e.g. C:/ or C:\
    if len(path) == 3 and path[1] == ":" and path[2] in "/\\":
        return path
    return path.rstrip("/\\")


def _unique_path_spellings(paths: Iterable[str]) -> tuple[str, ...]:
    """Dedupe path spellings that differ only by a trailing separator."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in paths:
        text = raw.strip()
        if not text:
            continue
        stored = text if text.endswith("/**") else _strip_trailing_sep(text)
        key = stored.replace("\\", "/")
        if key in seen:
            continue
        seen.add(key)
        out.append(stored)
    return tuple(out)


def merge_protect_rules(*groups: Iterable[ProtectRule]) -> tuple[ProtectRule, ...]:
    """Merge rules; same name → stronger action and union of paths/ops (never weaker)."""
    by_name: dict[str, ProtectRule] = {}
    order: list[str] = []
    for group in groups:
        for rule in group:
            key = rule.name.casefold()
            existing = by_name.get(key)
            if existing is None:
                by_name[key] = rule
                order.append(key)
                continue
            # Prefer keeping the earlier source label if equal; upgrade action/ops/paths.
            merged = ProtectRule(
                name=existing.name,
                paths=_unique_path_spellings([*existing.paths, *rule.paths]),
                action=_stronger_action(existing.action, rule.action),
                ops=_union_ops(existing.ops, rule.ops),
                source=existing.source
                if _ACTION_RANK[existing.action] >= _ACTION_RANK[rule.action]
                else rule.source
                if _ACTION_RANK[rule.action] > _ACTION_RANK[existing.action]
                else existing.source,
                raw_paths=_unique_path_spellings([*existing.raw_paths, *rule.raw_paths]),
            )
            # Source precedence for reporting: keep both via source of first, unless
            # only the new rule contributed — still mark as the stronger one's source
            # when actions differ; when equal, prefer global over repo for display.
            if existing.source != rule.source:
                if existing.source == "built-in" or rule.source == "built-in":
                    src: RuleSource = "built-in"
                elif "global" in {existing.source, rule.source}:
                    src = "global"
                else:
                    src = existing.source
                merged = replace(merged, source=src)
            by_name[key] = merged
    return tuple(by_name[k] for k in order)


def _mcp_unknown_from_file(path: Path) -> McpUnknownMode:
    if not path.is_file():
        return "deny"
    try:
        text = path.read_text(encoding="utf-8")
        return parse_mcp_unknown_mode(text, path=path)
    except (OSError, RulesError):
        return "deny"


def load_effective_rules(
    *,
    home: Path,
    workspace: Path | None = None,
) -> RulesLoadResult:
    """Load global + repo rules. Invalid source → empty for that source + error string."""
    gpath = global_rules_path(home)
    rpath = repo_rules_path(workspace)
    global_rules: list[ProtectRule] = []
    repo_rules: list[ProtectRule] = []
    global_error: str | None = None
    repo_error: str | None = None

    try:
        global_rules = load_rules_file(gpath, source="global")
    except RulesError as exc:
        global_error = str(exc)
        global_rules = []

    if rpath is not None and rpath.is_file():
        try:
            repo_rules = load_rules_file(rpath, source="repo")
        except RulesError as exc:
            repo_error = str(exc)
            repo_rules = []

    # Additive only: never drop global when merging repo.
    merged = merge_protect_rules(global_rules, repo_rules)
    return RulesLoadResult(
        rules=merged,
        global_error=global_error,
        repo_error=repo_error,
        global_path=gpath if gpath.is_file() or global_error else gpath,
        repo_path=rpath if rpath and rpath.is_file() else rpath,
        mcp_unknown=_mcp_unknown_effective(gpath, rpath),
    )


def _mcp_section_present(path: Path | None) -> bool:
    if path is None or not path.is_file():
        return False
    try:
        data = _tomllib().loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return False
    return isinstance(data, dict) and "mcp" in data


def _mcp_unknown_effective(
    gpath: Path, rpath: Path | None
) -> McpUnknownMode:
    """Allow only when at least one file sets ``unknown = \"allow\"`` and none set deny."""
    modes: list[McpUnknownMode] = []
    for path in (gpath, rpath):
        if path is None or not path.is_file() or not _mcp_section_present(path):
            continue
        modes.append(_mcp_unknown_from_file(path))
    if not modes:
        return "deny"
    if any(m == "deny" for m in modes):
        return "deny"
    return "allow"


def load_mcp_unknown_mode(
    *,
    home: Path,
    workspace: Path | None = None,
) -> McpUnknownMode:
    """Effective ``[mcp].unknown`` policy (default deny)."""
    return load_effective_rules(home=home, workspace=workspace).mcp_unknown


def expand_rule_path(pattern: str, *, home: Path) -> str:
    """Expand ~ / $HOME in a path pattern; keep globs intact."""
    home_s = str(home.expanduser().resolve())
    text = pattern.strip()
    if text == "~":
        return home_s
    if text.startswith("~/"):
        return home_s + text[1:]
    text = text.replace("${HOME}", home_s).replace("$HOME", home_s)
    if text.startswith("~"):
        # ~user not supported — treat as literal after expanduser best-effort
        try:
            return str(Path(text).expanduser())
        except OSError:
            return text
    return text


def _has_glob_meta(pattern: str) -> bool:
    return any(ch in pattern for ch in "*?[]")


def canonicalize_protect_path(pattern: str, *, home: Path) -> str:
    """Normalize a user protect path for storage (dedupe trailing slash / relatives).

    Glob patterns keep their meta characters; only trailing separators are stripped.
    Non-glob paths become absolute under ``home`` when relative.
    """
    text = pattern.strip()
    if not text:
        return text
    expanded = expand_rule_path(text, home=home)
    if _has_glob_meta(text):
        if expanded.endswith("/**"):
            return expanded
        return _strip_trailing_sep(expanded)
    raw = Path(expanded)
    if not raw.is_absolute():
        raw = home.expanduser().resolve() / expanded
    try:
        stored = str(_resolve_path(raw))
    except OSError:
        stored = str(raw)
    return _strip_trailing_sep(stored.replace("\\", "/"))


def protect_path_alias_key(pattern: str, *, home: Path) -> str:
    """Comparable key so ~/Vault, ~/Vault/, and abs aliases unprotect together."""
    # Canonicalize non-globs first so relative/abs/trailing-slash forms share a key.
    if _has_glob_meta(pattern):
        expanded = _strip_trailing_sep(expand_rule_path(pattern, home=home).replace("\\", "/"))
        if expand_rule_path(pattern, home=home).endswith("/**"):
            expanded = expand_rule_path(pattern, home=home).replace("\\", "/")
    else:
        expanded = canonicalize_protect_path(pattern, home=home)
    if _casefold_enabled():
        return expanded.casefold()
    return expanded


def _dedupe_protect_paths(paths: Iterable[str], *, home: Path) -> tuple[str, ...]:
    """Keep first spelling per alias key (trailing slash / relative equivalents)."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in paths:
        text = raw.strip()
        if not text:
            continue
        stored = canonicalize_protect_path(text, home=home)
        key = protect_path_alias_key(stored, home=home)
        if key in seen:
            continue
        seen.add(key)
        out.append(stored)
    return tuple(out)


def _casefold_enabled() -> bool:
    return sys.platform == "darwin"


def _norm_for_match(path: str) -> str:
    text = path.replace("\\", "/")
    if _casefold_enabled():
        return text.casefold()
    return text


def _resolve_path(path: Path) -> Path:
    try:
        return path.expanduser().resolve()
    except OSError:
        return Path(str(path.expanduser()))


def path_matches_pattern(path: Path, pattern: str, *, home: Path) -> bool:
    """True when path is the pattern target or under a directory pattern / glob."""
    expanded = expand_rule_path(pattern, home=home)
    candidate = _resolve_path(path)
    cand_s = _norm_for_match(str(candidate))

    # Glob patterns
    if any(ch in expanded for ch in "*?[]"):
        pat = _norm_for_match(expanded)
        if fnmatch.fnmatchcase(cand_s, pat):
            return True
        # Directory-style: pattern "foo/**" should match children
        if pat.endswith("/**"):
            prefix = pat[:-3]
            if cand_s == prefix or cand_s.startswith(prefix + "/"):
                return True
        # Also try matching as prefix when pattern ends with /**
        return False

    try:
        target = Path(expanded)
        if not target.is_absolute():
            # Relative patterns are relative to home (user intent for global rules)
            target = home.expanduser().resolve() / expanded
        target_r = _resolve_path(target)
    except OSError:
        return False

    tgt_s = _norm_for_match(str(target_r))
    if cand_s == tgt_s:
        return True
    return cand_s.startswith(tgt_s.rstrip("/") + "/")


def match_path(
    path: Path,
    rules: Iterable[ProtectRule],
    *,
    home: Path,
    op: ProtectOp,
) -> RuleMatch | None:
    """Return the strongest matching rule for this op, or None."""
    best: RuleMatch | None = None
    for rule in rules:
        if not rule.covers_op(op):
            continue
        for pattern in rule.paths:
            if path_matches_pattern(path, pattern, home=home):
                hit = RuleMatch(rule=rule, matched_pattern=pattern, path=_resolve_path(path))
                if best is None or _ACTION_RANK[rule.action] > _ACTION_RANK[best.rule.action]:
                    best = hit
                break
    return best


_ABS_PATH_TOKEN_RE = re.compile(r"(?:^|[\s;|&\"'=])(/[^\s;|&\"']+)")
_C_FLAG_RE = re.compile(
    r"(?i)(?:^|[\s;|&])(?:tar|git|make|env|busybox\s+tar)\b[^\n;|&]*?\s-C\s+([^\s;|&]+)"
)
_CD_RE = re.compile(
    r"(?i)(?:^|[\s;|&\"'(])(?:cd|pushd)\s+(?:--\s+)?([^\s;|&\"']+)"
)


def _shell_token_paths(
    token: str, *, scan_root: Path, home: Path, bases: list[Path]
) -> list[Path]:
    """Resolve one argv token (with redirect/dd noise + globs) to concrete paths."""
    from scope.core.shell_paths import (
        expand_shell_glob_token,
        strip_shell_path_noise,
        token_has_shell_glob,
    )

    cleaned = strip_shell_path_noise(token)
    if not cleaned:
        return []
    paths: list[Path] = []
    if token_has_shell_glob(cleaned):
        for root in bases:
            paths.extend(expand_shell_glob_token(cleaned, base=root))
        return paths
    for root in bases:
        path = _expand_shell_token(cleaned, workspace=scan_root, home=home, base=root)
        if path is None:
            try:
                path = _resolve_path(root / cleaned)
            except OSError:
                continue
        paths.append(path)
    return paths


def _shell_cd_bases(command: str, *, workspace: Path, home: Path) -> list[Path]:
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


def _expand_shell_token(
    token: str, *, workspace: Path, home: Path, base: Path | None = None
) -> Path | None:
    raw = token.strip().strip("'\"")
    if not raw or raw in {".", "./"}:
        if base is not None and raw in {".", "./"}:
            return _resolve_path(base)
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
        target = Path(expanded).expanduser()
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


def shell_mentions_custom_rule(
    command: str,
    rules: Iterable[ProtectRule],
    *,
    home: Path,
    workspace: Path,
    cwd: Path | None = None,
) -> RuleMatch | None:
    """Best-effort: resolve path-like tokens and match custom protect rules (shell op)."""
    from scope.core.shell_paths import (
        collect_redirect_and_dd_targets,
        iter_shell_argv_tokens,
        strip_shell_path_noise,
        token_has_shell_glob,
    )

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
    candidates: list[str] = []
    candidates.extend(m.group(1) for m in _ABS_PATH_TOKEN_RE.finditer(command))
    candidates.extend(m.group(1) for m in _C_FLAG_RE.finditer(command))
    candidates.extend(collect_redirect_and_dd_targets(command))
    for tok in iter_shell_argv_tokens(command):
        cleaned = strip_shell_path_noise(tok)
        if not cleaned or cleaned.startswith("-"):
            continue
        if cleaned not in candidates:
            candidates.append(cleaned)
    best: RuleMatch | None = None
    for token in candidates:
        paths = _shell_token_paths(token, scan_root=scan_root, home=hm, bases=bases)
        for path in paths:
            try:
                exists = path.exists() or path.is_symlink()
            except OSError:
                exists = False
            pathish = (
                "/" in token
                or token_has_shell_glob(token)
                or token.startswith(("~", ".", "$"))
                or strip_shell_path_noise(token) != token
            )
            if not exists and not pathish and not token_has_shell_glob(token):
                # Bare non-glob name must exist under scan_root (PR #75).
                continue
            hit = match_path(path, rules, home=hm, op="shell")
            if hit is None:
                hit = match_path(path.parent, rules, home=hm, op="shell")
            if hit is None:
                continue
            if best is None or _ACTION_RANK[hit.rule.action] > _ACTION_RANK[best.rule.action]:
                best = hit
            break
        if best is not None and _ACTION_RANK[best.rule.action] >= _ACTION_RANK["block"]:
            break
    if best is None:
        for rule in rules:
            if not rule.covers_op("shell"):
                continue
            for pattern in rule.paths:
                expanded = expand_rule_path(pattern, home=hm)
                prefix = re.sub(r"/?\*\*.*$", "", expanded)
                prefix = re.sub(r"/?\*.*$", "", prefix)
                if len(prefix) < 4:
                    continue
                needle = prefix
                hay = command
                if _casefold_enabled():
                    needle = needle.casefold()
                    hay = hay.casefold()
                if needle in hay:
                    hit = RuleMatch(rule=rule, matched_pattern=pattern, path=Path(prefix))
                    if best is None or _ACTION_RANK[rule.action] > _ACTION_RANK[best.rule.action]:
                        best = hit
    return best


def custom_block_roots(*, home: Path, workspace: Path | None) -> list[Path]:
    """Concrete directory/file roots from block rules for Seatbelt deny lists.

    Patterns with globs use the longest non-glob prefix. Warn rules are omitted
    (OS sandbox cannot warn — hooks handle those).
    """
    loaded = load_effective_rules(home=home, workspace=workspace)
    roots: list[Path] = []
    seen: set[str] = set()
    for rule in loaded.rules:
        if rule.action != "block":
            continue
        for pattern in rule.paths:
            expanded = expand_rule_path(pattern, home=home)
            # Strip glob suffix to a concrete parent
            cleaned = re.split(r"[*?\[]", expanded, maxsplit=1)[0]
            cleaned = cleaned.rstrip("/")
            if not cleaned:
                continue
            try:
                root = Path(cleaned)
                if not root.is_absolute():
                    root = home.expanduser().resolve() / cleaned
                root = _resolve_path(root)
            except OSError:
                continue
            key = str(root)
            if _casefold_enabled():
                key = key.casefold()
            if key not in seen:
                seen.add(key)
                roots.append(root)
    return roots


def builtin_rule_entries(*, home: Path) -> tuple[ProtectRule, ...]:
    """Synthetic display-only entries for ``scope rules`` (built-in trees)."""
    from scope.core.policy import AGENT_CONFIG_PROTECTED_RELATIVE, DEFAULT_PROTECTED_RELATIVE

    paths = [f"~/{rel}" for rel in DEFAULT_PROTECTED_RELATIVE]
    paths.extend(f"~/{rel}" for rel in AGENT_CONFIG_PROTECTED_RELATIVE)
    return (
        ProtectRule(
            name="Built-in credentials & agent config",
            paths=tuple(paths),
            action="block",
            ops=ALL_OPS,
            source="built-in",
            raw_paths=tuple(paths),
        ),
    )


def rules_toml_dumps(rules: Iterable[ProtectRule]) -> str:
    """Serialize protect rules to TOML (stdlib only — no tomli_w)."""
    chunks: list[str] = [
        "# Scope protect rules — see docs/RULES.md",
        "# Repo .scope.toml can only add protection; it cannot weaken these.",
        "",
    ]
    for rule in rules:
        chunks.append("[[protect]]")
        chunks.append(f"name = {_toml_str(rule.name)}")
        path_items = ", ".join(_toml_str(p) for p in rule.raw_paths or rule.paths)
        chunks.append(f"paths = [{path_items}]")
        chunks.append(f'action = "{rule.action}"')
        ops = ", ".join(f'"{op}"' for op in rule.ops)
        chunks.append(f"ops = [{ops}]")
        chunks.append("")
    return "\n".join(chunks).rstrip() + "\n"


def _toml_str(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def write_global_rules(home: Path, rules: Iterable[ProtectRule]) -> Path:
    """Atomically rewrite ``~/.scope/rules.toml`` and restore owner-read-only (D065/D071)."""
    path = global_rules_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = rules_toml_dumps(rules)
    # Preserve optional [mcp] when rewriting protect rules (D080).
    if path.is_file():
        try:
            prior = _tomllib().loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            prior = None
        if isinstance(prior, dict) and isinstance(prior.get("mcp"), dict):
            mcp = prior["mcp"]
            unknown = mcp.get("unknown", "deny")
            if isinstance(unknown, str) and unknown in _MCP_UNKNOWN_VALUES:
                text = text.rstrip() + f'\n\n[mcp]\nunknown = "{unknown}"\n'
    unlock_for_write(path)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".rules.",
        suffix=".toml.tmp",
        dir=str(path.parent),
        text=True,
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    lock_managed(path, mode=MANAGED_READONLY_MODE)
    return path


def write_repo_rules(workspace: Path, rules: Iterable[ProtectRule]) -> Path:
    """Write repo ``.scope.toml`` (team-shared; not 0444 — git-tracked)."""
    path = workspace.expanduser().resolve() / REPO_RULES_NAME
    path.write_text(rules_toml_dumps(rules), encoding="utf-8")
    return path


def load_mutable_rules(path: Path, *, source: RuleSource) -> list[ProtectRule]:
    """Load rules for editing; missing file → empty; invalid → raise RulesError."""
    if not path.is_file():
        return []
    return load_rules_file(path, source=source)


def add_protect_rule(
    *,
    home: Path,
    workspace: Path | None,
    path_pattern: str,
    name: str | None,
    action: ProtectAction,
    repo: bool,
) -> ProtectRule:
    """Append (or strengthen) a protect rule in global or repo file."""
    pattern = path_pattern.strip()
    if not pattern:
        raise RulesError("path must be non-empty")
    stored = canonicalize_protect_path(pattern, home=home)
    rule_name = (name or _default_name(pattern)).strip()
    new_rule = ProtectRule(
        name=rule_name,
        paths=(stored,),
        action=action,
        ops=ALL_OPS,
        source="repo" if repo else "global",
        raw_paths=(stored,),
    )
    if repo:
        if workspace is None:
            raise RulesError("--repo requires a workspace (cwd or --workspace)")
        target = workspace.expanduser().resolve() / REPO_RULES_NAME
        existing = load_mutable_rules(target, source="repo")
        # Re-canonicalize existing spellings so ~/Vault + ~/Vault/ collapse.
        existing = [
            replace(
                rule,
                paths=_dedupe_protect_paths(rule.paths, home=home),
                raw_paths=_dedupe_protect_paths(rule.raw_paths, home=home),
            )
            for rule in existing
        ]
        merged = list(merge_protect_rules(existing, [new_rule]))
        write_repo_rules(workspace, merged)
    else:
        target = global_rules_path(home)
        existing = load_mutable_rules(target, source="global")
        existing = [
            replace(
                rule,
                paths=_dedupe_protect_paths(rule.paths, home=home),
                raw_paths=_dedupe_protect_paths(rule.raw_paths, home=home),
            )
            for rule in existing
        ]
        merged = list(merge_protect_rules(existing, [new_rule]))
        write_global_rules(home, merged)
    return new_rule


def remove_protect_rule(
    *,
    home: Path,
    workspace: Path | None,
    selector: str,
    repo: bool | None = None,
) -> list[str]:
    """Remove rules by name or path pattern. Returns human messages of what changed."""
    selector = selector.strip()
    if not selector:
        raise RulesError("provide a path or rule name to unprotect")
    messages: list[str] = []

    def _filter(rules: list[ProtectRule]) -> tuple[list[ProtectRule], list[str]]:
        kept: list[ProtectRule] = []
        removed: list[str] = []
        sel = selector.casefold()
        sel_key = protect_path_alias_key(selector, home=home)
        for rule in rules:
            if rule.name.casefold() == sel:
                removed.append(f"rule {rule.name!r}")
                continue
            remaining = []
            for p in rule.raw_paths:
                if p == selector or p.casefold() == sel:
                    continue
                if protect_path_alias_key(p, home=home) == sel_key:
                    continue
                remaining.append(p)
            if len(remaining) != len(rule.raw_paths):
                removed.append(f"path {selector!r} from rule {rule.name!r}")
                if remaining:
                    kept.append(
                        ProtectRule(
                            name=rule.name,
                            paths=tuple(remaining),
                            action=rule.action,
                            ops=rule.ops,
                            source=rule.source,
                            raw_paths=tuple(remaining),
                        )
                    )
                continue
            kept.append(rule)
        return kept, removed

    targets: list[tuple[str, Path, RuleSource]] = []
    if repo is True:
        if workspace is None:
            raise RulesError("--repo requires a workspace")
        targets.append(("repo", workspace.resolve() / REPO_RULES_NAME, "repo"))
    elif repo is False:
        targets.append(("global", global_rules_path(home), "global"))
    else:
        targets.append(("global", global_rules_path(home), "global"))
        if workspace is not None:
            rp = workspace.resolve() / REPO_RULES_NAME
            if rp.is_file():
                targets.append(("repo", rp, "repo"))

    for label, path, source in targets:
        if not path.is_file():
            continue
        existing = load_mutable_rules(path, source=source)
        kept, removed = _filter(existing)
        if not removed:
            continue
        if source == "global":
            write_global_rules(home, kept)
        else:
            if kept:
                write_repo_rules(workspace if workspace else path.parent, kept)
            else:
                try:
                    unlock_for_write(path)
                except OSError:
                    pass
                path.unlink(missing_ok=True)
        messages.extend(f"removed {r} from {label}" for r in removed)

    if not messages:
        raise RulesError(f"no matching protect rule for {selector!r}")
    return messages


def _default_name(pattern: str) -> str:
    base = pattern.rstrip("/").rstrip("*").rstrip("/")
    base = base.split("/")[-1] or pattern
    return f"Protect {base}"[:120]


def is_rules_config_path(path: Path, *, home: Path, workspace: Path | None) -> bool:
    """True when path is the global or repo rules file (agent must not rewrite)."""
    resolved = _resolve_path(path)
    try:
        if resolved == _resolve_path(global_rules_path(home)):
            return True
    except OSError:
        pass
    if workspace is not None:
        try:
            if resolved == _resolve_path(workspace / REPO_RULES_NAME):
                return True
        except OSError:
            pass
    # Basename fallback for relative `.scope.toml` writes
    if resolved.name == REPO_RULES_NAME:
        return True
    if resolved.name == "rules.toml" and resolved.parent.name == ".scope":
        return True
    return False
