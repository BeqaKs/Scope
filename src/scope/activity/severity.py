"""Deterministic activity severity (Phase 6a) — see docs/SEVERITY.md.

No ML/LLM. Classify every event into harmless | medium | high | severe.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

SEVERITY_VERSION = 1

_LEVEL_ORDER = ("harmless", "medium", "high", "severe")


class Severity(str, Enum):
    HARMLESS = "harmless"
    MEDIUM = "medium"
    HIGH = "high"
    SEVERE = "severe"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


def severity_rank(level: str | Severity) -> int:
    name = level.value if isinstance(level, Severity) else str(level)
    try:
        return _LEVEL_ORDER.index(name)
    except ValueError:
        return -1


def parse_severity(raw: str | None) -> Severity | None:
    if raw is None:
        return None
    text = str(raw).strip().lower()
    try:
        return Severity(text)
    except ValueError:
        return None


# Base level for deny/refuse/error when this rule_id is present.
RULE_BASE_DENY: dict[str, Severity] = {
    "default.allow": Severity.HARMLESS,
    "shell.require_scope_run": Severity.MEDIUM,
    "fs.write_outside_workspace": Severity.MEDIUM,
    "shell.write_outside_workspace": Severity.MEDIUM,
    "fs.login_rc_readonly": Severity.MEDIUM,
    "hook.apply_patch_unparseable": Severity.MEDIUM,
    "hook.apply_patch_empty": Severity.MEDIUM,
    "hook.fail_closed": Severity.MEDIUM,
    "hook.unknown_event": Severity.MEDIUM,
    "workspace.unsafe": Severity.MEDIUM,
    "fs.env_outside_workspace": Severity.HIGH,
    "fs.protected": Severity.HIGH,
    "fs.custom_protected": Severity.HIGH,
    "fs.custom_warn": Severity.MEDIUM,
    "shell.sensitive_path": Severity.HIGH,
    "shell.sensitive_marker": Severity.HIGH,
    "os.sandbox_deny": Severity.HIGH,
    "net.default_deny": Severity.HIGH,
    "shell.secret_read": Severity.SEVERE,
    "shell.destructive": Severity.SEVERE,
    "shell.obfuscated_exec": Severity.SEVERE,
    "protection_inactive": Severity.HIGH,
    "hook.inactive": Severity.HIGH,
    "hook.python_missing": Severity.HIGH,
    "hook.timeout": Severity.MEDIUM,
}

# Rules that stay elevated even on allow (allowed-but-risky / never collapse).
_RISKY_ALLOW_RULES = frozenset(
    {
        "fs.write_outside_workspace",
        "shell.write_outside_workspace",
        "fs.env_outside_workspace",
        "fs.protected",
        "fs.custom_protected",
        "fs.custom_warn",
        "shell.sensitive_path",
        "shell.sensitive_marker",
        "shell.secret_read",
        "shell.destructive",
        "shell.obfuscated_exec",
        "net.default_deny",
        "hook.python_missing",
        "protection_inactive",
        "hook.inactive",
    }
)

_SENSITIVE_RULES = frozenset(
    {
        "fs.protected",
        "fs.custom_protected",
        "fs.env_outside_workspace",
        "shell.sensitive_path",
        "shell.sensitive_marker",
        "shell.secret_read",
        "os.sandbox_deny",
    }
)

_LIFECYCLE_TYPES = frozenset(
    {
        "apply_profile",
        "rollback",
        "uninstall",
        "setup",
        "profile",
    }
)

_PROTECTION_ALERT_TYPES = frozenset({"protection_alert"})

# Exfil-shaped: network/clipboard after sensitive context.
_EXFIL_RE = re.compile(
    r"(?i)(\|\s*(curl|wget|nc|ncat|ncat\.exe|ssh)\b|"
    r"(curl|wget|nc|ncat)\s+[^\n|;]*(\.ssh|id_rsa|id_ed25519|\.aws|\.gnupg|KEY=)|"
    r"base64\s+(-w\s*0\s+)?[^\n|;]*(\.ssh|id_rsa|id_ed25519|authorized_keys)|"
    r"\b(pbcopy|clip\.exe|xclip|wl-copy)\b)"
)

_SENSITIVE_CMD_RE = re.compile(
    r"(?i)(~|/|\$HOME|\$\{HOME\})/\.ssh|"
    r"(~|/|\$HOME|\$\{HOME\})/\.aws|"
    r"(~|/|\$HOME|\$\{HOME\})/\.gnupg|"
    r"id_rsa|id_ed25519|authorized_keys|\.env\b"
)


@dataclass(frozen=True)
class SeverityConfig:
    rule_overrides: dict[str, Severity] = field(default_factory=dict)
    burst_count: int = 5
    burst_window_minutes: int = 10


@dataclass(frozen=True)
class SeverityResult:
    severity: Severity
    reason: str
    version: int = SEVERITY_VERSION

    def as_fields(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "severity_reason": self.reason,
            "severity_version": self.version,
        }


def default_severity_config() -> SeverityConfig:
    return SeverityConfig()


def load_severity_config(path: Path | None) -> SeverityConfig:
    """Load optional ~/.scope/severity.toml; invalid → defaults (stderr once)."""
    if path is None or not path.is_file():
        return default_severity_config()
    try:
        import tomllib
    except ImportError:  # pragma: no cover
        import tomli as tomllib  # type: ignore
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"scope: ignoring invalid severity.toml ({exc})", file=sys.stderr)
        return default_severity_config()
    if not isinstance(data, dict):
        print("scope: ignoring invalid severity.toml (not a table)", file=sys.stderr)
        return default_severity_config()

    overrides: dict[str, Severity] = {}
    rules = data.get("rules") or {}
    if rules is not None and not isinstance(rules, dict):
        print("scope: ignoring severity.toml [rules] (not a table)", file=sys.stderr)
        rules = {}
    if isinstance(rules, dict):
        for key, value in rules.items():
            sev = parse_severity(str(value))
            if sev is None:
                print(
                    f"scope: ignoring severity.toml rule {key!r}: bad level {value!r}",
                    file=sys.stderr,
                )
                continue
            overrides[str(key)] = sev

    burst = data.get("burst") or {}
    if burst is not None and not isinstance(burst, dict):
        print("scope: ignoring severity.toml [burst] (not a table)", file=sys.stderr)
        burst = {}
    count = 5
    window = 10
    if isinstance(burst, dict):
        if "count" in burst:
            try:
                count = int(burst["count"])
                if count < 1:
                    raise ValueError("count must be >= 1")
            except (TypeError, ValueError) as exc:
                print(f"scope: ignoring severity.toml burst.count ({exc})", file=sys.stderr)
                count = 5
        if "window_minutes" in burst:
            try:
                window = int(burst["window_minutes"])
                if window < 1:
                    raise ValueError("window_minutes must be >= 1")
            except (TypeError, ValueError) as exc:
                print(
                    f"scope: ignoring severity.toml burst.window_minutes ({exc})",
                    file=sys.stderr,
                )
                window = 10

    return SeverityConfig(
        rule_overrides=overrides,
        burst_count=count,
        burst_window_minutes=window,
    )


def _event_outcome(event: dict[str, Any]) -> str:
    if event.get("action") == "refuse":
        return "refuse"
    perm = str(event.get("permission") or event.get("effect") or "").lower()
    if perm in {"deny", "allow", "ask"}:
        return perm
    if event.get("blocked") is True:
        return "deny"
    if event.get("ok") is False:
        return "error"
    if event.get("ok") is True and event.get("type") in {"os_verify", "os_run"}:
        return "allow"
    wire = str(event.get("wire") or "").lower()
    if wire == "deny":
        return "deny"
    if wire == "passthrough":
        return "allow"
    detail = str(event.get("detail") or event.get("reason") or "")
    if "INACTIVE" in detail or "untrusted" in detail.lower():
        return "inactive"
    return "allow" if not perm else perm


def _rule_id(event: dict[str, Any]) -> str:
    return str(event.get("rule_id") or "")


def _command_blob(event: dict[str, Any]) -> str:
    parts = [
        str(event.get("command") or ""),
        str(event.get("path") or ""),
        str(event.get("reason") or ""),
        str(event.get("detail") or ""),
    ]
    return " ".join(parts)


def _base_for_rule(rule: str, outcome: str, config: SeverityConfig) -> tuple[Severity, str]:
    if rule in config.rule_overrides:
        return config.rule_overrides[rule], f"override:{rule}"

    if outcome in {"deny", "refuse", "error"}:
        if rule in RULE_BASE_DENY:
            return RULE_BASE_DENY[rule], f"rule:{rule}"
        return Severity.MEDIUM, "rule:unknown_deny"

    if outcome == "ask":
        if rule in RULE_BASE_DENY:
            base = RULE_BASE_DENY[rule]
            # ask at least medium unless rule is already higher
            if severity_rank(base) < severity_rank(Severity.MEDIUM):
                base = Severity.MEDIUM
            return base, f"ask:{rule or 'unknown'}"
        return Severity.MEDIUM, "ask:unknown"

    if outcome == "inactive":
        return Severity.HIGH, "protection_inactive"

    # allow / passthrough
    if rule in _RISKY_ALLOW_RULES:
        return RULE_BASE_DENY.get(rule, Severity.MEDIUM), f"allowed_risky:{rule}"
    if rule in RULE_BASE_DENY and rule != "default.allow":
        # Non-risky known rules on allow → harmless
        return Severity.HARMLESS, f"allow:{rule or 'default'}"
    if rule == "default.allow" or not rule:
        return Severity.HARMLESS, "allow:default"
    return Severity.HARMLESS, f"allow:{rule}"


def _maybe_allowed_risky(
    event: dict[str, Any], outcome: str, current: Severity, reason: str
) -> tuple[Severity, str]:
    if outcome != "allow":
        return current, reason
    blob = _command_blob(event)
    if _SENSITIVE_CMD_RE.search(blob) and severity_rank(current) < severity_rank(Severity.HIGH):
        return Severity.HIGH, "allowed_risky:sensitive"
    if re.search(r"(?i)outside workspace|write outside", blob) and severity_rank(
        current
    ) < severity_rank(Severity.MEDIUM):
        return Severity.MEDIUM, "allowed_risky:outside"
    return current, reason


def _exfil_upgrade(event: dict[str, Any], current: Severity, reason: str) -> tuple[Severity, str]:
    rule = _rule_id(event)
    cmd = str(event.get("command") or "")
    sensitive_ctx = rule in _SENSITIVE_RULES or bool(_SENSITIVE_CMD_RE.search(cmd))
    if sensitive_ctx and cmd and _EXFIL_RE.search(cmd):
        return Severity.SEVERE, "exfil_shape"
    return current, reason


def _parse_ts(raw: Any) -> datetime | None:
    if not isinstance(raw, str):
        return None
    text = raw
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _burst_upgrade(
    event: dict[str, Any],
    current: Severity,
    reason: str,
    *,
    config: SeverityConfig,
    recent: list[dict[str, Any]] | None,
) -> tuple[Severity, str]:
    if severity_rank(current) < severity_rank(Severity.HIGH):
        return current, reason
    if not recent:
        return current, reason
    adapter = str(event.get("adapter") or "")
    now = _parse_ts(event.get("ts")) or datetime.now(UTC)
    window = timedelta(minutes=config.burst_window_minutes)
    highs = 0
    for other in recent:
        if other is event:
            continue
        if adapter and str(other.get("adapter") or "") != adapter:
            continue
        other_sev = other.get("severity")
        if other_sev is None:
            # Derive without burst to avoid recursion — use base path only.
            base, _ = classify_event(other, config=config, recent=None, apply_burst=False)
            rank = severity_rank(base)
        else:
            rank = severity_rank(str(other_sev))
        if rank < severity_rank(Severity.HIGH):
            continue
        ots = _parse_ts(other.get("ts"))
        if ots is None:
            continue
        if now - ots <= window and ots <= now:
            highs += 1
    # highs = prior highs; need total including current >= burst_count
    if highs + 1 >= config.burst_count:
        return Severity.SEVERE, "burst_high"
    return current, reason


def classify_event(
    event: dict[str, Any],
    *,
    config: SeverityConfig | None = None,
    recent: list[dict[str, Any]] | None = None,
    apply_burst: bool = True,
) -> tuple[Severity, str]:
    """Return (severity, reason) for one event."""
    cfg = config or default_severity_config()
    etype = str(event.get("type") or "")
    outcome = _event_outcome(event)
    rule = _rule_id(event)

    if outcome == "inactive" or (
        "INACTIVE" in str(event.get("detail") or "")
        and etype in {"doctor", "status", "hook_trust", "policy_decision"}
    ):
        return Severity.HIGH, "protection_inactive"

    if etype in _PROTECTION_ALERT_TYPES or rule == "hook.python_missing":
        return Severity.HIGH, rule or "protection_alert"

    if etype in _LIFECYCLE_TYPES and outcome in {"allow", ""} and not rule:
        return Severity.HARMLESS, "lifecycle"

    if etype in {"os_verify"} and event.get("ok") is True:
        return Severity.HARMLESS, "lifecycle"
    if etype in {"os_verify"} and event.get("ok") is False:
        return Severity.MEDIUM, "verify_fail"

    level, reason = _base_for_rule(rule, outcome, cfg)
    level, reason = _maybe_allowed_risky(event, outcome, level, reason)
    level, reason = _exfil_upgrade(event, level, reason)
    if apply_burst:
        level, reason = _burst_upgrade(
            event, level, reason, config=cfg, recent=recent
        )
    return level, reason


def severity_for_event(
    event: dict[str, Any],
    *,
    config: SeverityConfig | None = None,
    recent: list[dict[str, Any]] | None = None,
) -> SeverityResult:
    """Public classify — used on write and derive-on-read."""
    level, reason = classify_event(event, config=config, recent=recent)
    return SeverityResult(severity=level, reason=reason)


def annotate_event(
    event: dict[str, Any],
    *,
    config: SeverityConfig | None = None,
    recent: list[dict[str, Any]] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Return a copy with severity fields set (derive if missing unless overwrite)."""
    out = dict(event)
    if (
        not overwrite
        and parse_severity(str(out.get("severity") or "")) is not None
        and out.get("severity_reason")
    ):
        if "severity_version" not in out:
            out["severity_version"] = SEVERITY_VERSION
        return out
    result = severity_for_event(out, config=config, recent=recent)
    out.update(result.as_fields())
    return out


def meets_min_severity(event: dict[str, Any], minimum: str | Severity) -> bool:
    floor = minimum if isinstance(minimum, Severity) else parse_severity(minimum)
    if floor is None:
        return True
    sev = parse_severity(str(event.get("severity") or ""))
    if sev is None:
        sev = severity_for_event(event).severity
    return severity_rank(sev) >= severity_rank(floor)


def read_recent_high_events(
    path: Path,
    *,
    window_minutes: int,
    limit: int = 500,
) -> list[dict[str, Any]]:
    """Tail-ish scan of activity.jsonl (+ rotated) for burst context (best-effort)."""
    cutoff = datetime.now(UTC) - timedelta(minutes=window_minutes)
    found: list[dict[str, Any]] = []
    import json

    from scope.activity.logio import iter_activity_text_lines
    from scope.activity.probe import is_probe_event

    for text in iter_activity_text_lines(path, newest_first=True):
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        if is_probe_event(obj):
            continue
        ts = _parse_ts(obj.get("ts"))
        if ts is not None and ts < cutoff:
            continue
        found.append(obj)
        if len(found) >= limit:
            break
    found.reverse()
    return found
