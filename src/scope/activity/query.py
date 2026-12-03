"""Query redacted activity JSONL — skip corrupt lines; never invent secrets."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from scope.activity.probe import is_probe_event
from scope.activity.redact import redact_obj
from scope.activity.severity import (
    Severity,
    annotate_event,
    load_severity_config,
    meets_min_severity,
)


@dataclass
class ActivityQueryResult:
    events: list[dict[str, Any]] = field(default_factory=list)
    lines_total: int = 0
    lines_ok: int = 0
    lines_bad: int = 0
    truncated: bool = False


def _parse_since(since: str | None) -> datetime | None:
    if not since:
        return None
    text = since.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _event_ts(event: dict[str, Any]) -> datetime | None:
    raw = event.get("ts")
    if not isinstance(raw, str):
        return None
    text = raw
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _is_blocked(event: dict[str, Any]) -> bool:
    if event.get("blocked") is True:
        return True
    if event.get("permission") == "deny":
        return True
    if event.get("effect") == "deny":
        return True
    if event.get("ok") is False and event.get("type") in {"os_verify", "os_run", "hardlink_preflight"}:
        return True
    if event.get("action") == "refuse":
        return True
    # Sandbox denial recorded on os_run (returncode alone is not enough — see denials.py).
    if event.get("type") == "os_run" and event.get("rule_id") == "os.sandbox_deny":
        return True
    return False


def iter_activity_lines(path: Path) -> Iterator[tuple[int, dict[str, Any] | None]]:
    """Yield (line_no, event_or_None). None means corrupt/unparseable."""
    if not path.is_file():
        return
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                yield i, None
                continue
            if not isinstance(obj, dict):
                yield i, None
                continue
            yield i, redact_obj(obj)


def query_activity(
    path: Path,
    *,
    since: str | None = None,
    blocked_only: bool = False,
    profile: str | None = None,
    limit: int = 200,
    event_type: str | None = None,
    min_severity: str | Severity | None = None,
    severity_config_path: Path | None = None,
    derive_severity: bool = True,
) -> ActivityQueryResult:
    """Load activity events newest-last (file order), filter, cap at limit from the end."""
    since_dt = _parse_since(since)
    matched: list[dict[str, Any]] = []
    result = ActivityQueryResult()
    cfg = load_severity_config(severity_config_path) if severity_config_path else None
    # First pass collect for burst context when deriving.
    raw_ok: list[dict[str, Any]] = []
    for _line_no, event in iter_activity_lines(path):
        result.lines_total += 1
        if event is None:
            result.lines_bad += 1
            continue
        result.lines_ok += 1
        raw_ok.append(event)

    # Burst / derive context excludes probe-tagged self-test lines (D045).
    recent_ctx = [e for e in raw_ok if not is_probe_event(e)]
    for event in raw_ok:
        if is_probe_event(event):
            continue
        annotated = (
            annotate_event(event, config=cfg, recent=recent_ctx)
            if derive_severity
            else dict(event)
        )
        if since_dt is not None:
            ts = _event_ts(annotated)
            if ts is None or ts < since_dt:
                continue
        if blocked_only and not _is_blocked(annotated):
            continue
        if profile and str(annotated.get("profile") or "") != profile:
            continue
        if event_type and str(annotated.get("type") or "") != event_type:
            continue
        if min_severity and not meets_min_severity(annotated, min_severity):
            continue
        matched.append(annotated)

    if limit > 0 and len(matched) > limit:
        result.truncated = True
        matched = matched[-limit:]
    result.events = matched
    return result


def format_activity_text(result: ActivityQueryResult) -> str:
    lines: list[str] = []
    for event in result.events:
        ts = event.get("ts", "?")
        etype = event.get("type", "?")
        evidence = event.get("evidence", "?")
        severity = event.get("severity") or ""
        permission = event.get("permission") or event.get("effect") or ""
        rule = event.get("rule_id") or ""
        reason = event.get("reason") or event.get("detail") or event.get("user_message") or ""
        bits = [str(ts), str(etype), f"evidence={evidence}"]
        if severity:
            bits.append(f"severity={severity}")
        if permission:
            bits.append(str(permission))
        if rule:
            bits.append(f"rule={rule}")
        if reason:
            bits.append(str(reason)[:160])
        lines.append(" | ".join(bits))
    footer = (
        f"# events={len(result.events)} ok_lines={result.lines_ok} "
        f"bad_lines={result.lines_bad} truncated={result.truncated}"
    )
    lines.append(footer)
    return "\n".join(lines)


def summarize_activity(result: ActivityQueryResult) -> dict[str, Any]:
    by_type: dict[str, int] = {}
    by_rule: dict[str, int] = {}
    blocked = 0
    for event in result.events:
        t = str(event.get("type") or "unknown")
        by_type[t] = by_type.get(t, 0) + 1
        if not _is_blocked(event):
            continue
        blocked += 1
        rule = str(event.get("rule_id") or "")
        if rule:
            by_rule[rule] = by_rule.get(rule, 0) + 1
    top_blocked_rules = sorted(by_rule.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    return {
        "events": len(result.events),
        "blocked": blocked,
        "by_type": by_type,
        "top_rules": [{"rule_id": r, "count": c} for r, c in top_blocked_rules],
        "bad_lines": result.lines_bad,
        "truncated": result.truncated,
    }
