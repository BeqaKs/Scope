"""Persistent high-severity alerts under ~/.scope (D053 owner defaults).

Missing hook Python allows the turn (anti-brick) but must surface loudly:
- flag file ``~/.scope/alerts/hook_python_missing`` (doctor fails while present)
- activity.jsonl event with stored ``severity=high`` (ScopeBar / ``scope watch``)

Clear the flag after a successful init/setup/repair once hook Python works again.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scope.config.paths import ScopePaths
from scope.hardening.permissions import FILE_MODE, ensure_private_file

PYTHON_MISSING_FLAG = "hook_python_missing"
PYTHON_MISSING_RULE = "hook.python_missing"
PYTHON_MISSING_REASON = (
    "Hook Python missing — Scope allowed this turn so your agent keeps working. "
    "Fix: scope doctor"
)


def alerts_dir(paths: ScopePaths) -> Path:
    return paths.scope_home / "alerts"


def python_missing_flag_path(paths: ScopePaths) -> Path:
    return alerts_dir(paths) / PYTHON_MISSING_FLAG


def python_missing_alert_active(paths: ScopePaths) -> bool:
    return python_missing_flag_path(paths).is_file()


def clear_python_missing_alert(paths: ScopePaths) -> None:
    flag = python_missing_flag_path(paths)
    try:
        if flag.is_file():
            flag.unlink()
    except OSError:
        pass


def raise_python_missing_alert(
    paths: ScopePaths,
    *,
    adapter: str = "cursor",
    emit_activity: bool = True,
) -> Path | None:
    """Write flag + high-severity activity event. Returns flag path or None."""
    if not paths.scope_home.is_dir():
        return None
    try:
        alerts_dir(paths).mkdir(mode=0o700, parents=True, exist_ok=True)
        alerts_dir(paths).chmod(0o700)
    except OSError:
        return None

    flag = python_missing_flag_path(paths)
    ts = datetime.now(timezone.utc).isoformat()
    try:
        ensure_private_file(
            flag,
            json.dumps(
                {
                    "rule_id": PYTHON_MISSING_RULE,
                    "raised_at": ts,
                    "adapter": adapter,
                    "detail": PYTHON_MISSING_REASON,
                },
                indent=2,
            )
            + "\n",
        )
    except OSError:
        return None

    if emit_activity:
        _append_activity_event(
            paths,
            {
                "ts": ts,
                "type": "protection_alert",
                "evidence": "observed",
                "adapter": adapter,
                "permission": "allow",
                "rule_id": PYTHON_MISSING_RULE,
                "reason": PYTHON_MISSING_REASON,
                "severity": "high",
                "severity_reason": PYTHON_MISSING_RULE,
                "severity_version": 1,
            },
        )
    return flag


def _append_activity_event(paths: ScopePaths, record: dict[str, Any]) -> None:
    """Append one JSONL line (same shape ScopeBar / scope watch already read)."""
    log = paths.logs_dir / "activity.jsonl"
    try:
        paths.logs_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        try:
            log.chmod(FILE_MODE)
        except OSError:
            pass
    except OSError:
        pass


def shell_raise_python_missing_snippet() -> str:
    """POSIX sh: write flag + high-severity JSONL when SCOPE_HOME exists.

    Embedded in hook launchers so the alert still fires when Python cannot start.
    """
    # Heredocs keep JSON readable; adapter/ts expand from the running shell.
    return f"""
  if [ -n "$SCOPE_HOME" ] && [ -d "$SCOPE_HOME" ]; then
    mkdir -p "$SCOPE_HOME/alerts" "$SCOPE_HOME/logs" 2>/dev/null || true
    _scope_ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ" 2>/dev/null || echo "")
    _scope_ad="${{SCOPE_ADAPTER:-cursor}}"
    cat > "$SCOPE_HOME/alerts/{PYTHON_MISSING_FLAG}" <<SCOPE_ALERT_EOF
{{"rule_id":"{PYTHON_MISSING_RULE}","raised_at":"$_scope_ts","adapter":"$_scope_ad","detail":"Hook Python missing"}}
SCOPE_ALERT_EOF
    chmod 600 "$SCOPE_HOME/alerts/{PYTHON_MISSING_FLAG}" 2>/dev/null || true
    cat >> "$SCOPE_HOME/logs/activity.jsonl" <<SCOPE_ALERT_EOF
{{"ts":"$_scope_ts","type":"protection_alert","evidence":"observed","adapter":"$_scope_ad","permission":"allow","rule_id":"{PYTHON_MISSING_RULE}","reason":"Hook Python missing — Scope allowed this turn so your agent keeps working. Fix: scope doctor","severity":"high","severity_reason":"{PYTHON_MISSING_RULE}","severity_version":1}}
SCOPE_ALERT_EOF
  fi
"""
