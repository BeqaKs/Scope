"""Query redacted activity JSONL — skip corrupt lines; never invent secrets."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from scope.activity.logio import (
    DEFAULT_BACKUP_COUNT,
    activity_log_files,
    iter_activity_text_lines,
    iter_jsonl_lines,
)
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


class ActivitySinceError(ValueError):
    """Raised when ``--since`` is present but not a valid ISO-8601 timestamp."""


def parse_since(since: str | None) -> datetime | None:
    """Parse an optional ISO-8601 ``--since`` bound.

    Returns ``None`` when ``since`` is omitted/blank. Raises
    :class:`ActivitySinceError` when a value is provided but cannot be parsed
    (callers must not treat invalid input as “no filter”).
    """
    if since is None:
        return None
    text = since.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise ActivitySinceError(
            f"Invalid --since {since!r}; use an ISO-8601 timestamp "
            "(e.g. 2026-01-01T00:00:00+00:00)."
        ) from exc


def _parse_since(since: str | None) -> datetime | None:
    """Backward-compatible alias for :func:`parse_since`."""
    return parse_since(since)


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


def _parse_line(text: str, *, re_redact: bool = True) -> dict[str, Any] | None:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    return redact_obj(obj) if re_redact else obj


def iter_activity_lines(
    path: Path,
    *,
    include_rotated: bool = True,
    backup_count: int = DEFAULT_BACKUP_COUNT,
    re_redact: bool = True,
) -> Iterator[tuple[int, dict[str, Any] | None]]:
    """Yield (line_no, event_or_None). None means corrupt/unparseable.

    Reads rotated peers (``activity.jsonl.N``) then the live file, oldest first.
    """
    line_no = 0
    files = activity_log_files(
        path, backup_count=backup_count, include_rotated=include_rotated
    )
    if not files:
        return
    for file_path in files:
        for text in iter_jsonl_lines(file_path):
            line_no += 1
            yield line_no, _parse_line(text, re_redact=re_redact)


def _passes_filters(
    event: dict[str, Any],
    *,
    since_dt: datetime | None,
    blocked_only: bool,
    profile: str | None,
    event_type: str | None,
    min_severity: str | Severity | None,
) -> bool:
    if is_probe_event(event):
        return False
    if since_dt is not None:
        ts = _event_ts(event)
        if ts is None or ts < since_dt:
            return False
    if blocked_only and not _is_blocked(event):
        return False
    if profile and str(event.get("profile") or "") != profile:
        return False
    if event_type and str(event.get("type") or "") != event_type:
        return False
    if min_severity and not meets_min_severity(event, min_severity):
        return False
    return True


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
    include_rotated: bool = True,
    backup_count: int = DEFAULT_BACKUP_COUNT,
    re_redact: bool = True,
) -> ActivityQueryResult:
    """Load activity events newest-last (file order), filter, cap at limit from the end.

    When ``limit > 0``, scans newest-first across live + rotated logs and stops once
    enough matches are collected (avoids full-file redact/annotate on huge logs).

    ``re_redact`` defaults on (D018). Status may turn it off when events were
    already redacted at write time.
    """
    since_dt = _parse_since(since)
    result = ActivityQueryResult()
    cfg = load_severity_config(severity_config_path) if severity_config_path else None

    if limit > 0:
        # Newest-first gather, then reverse for chronological result.
        matched_rev: list[dict[str, Any]] = []
        recent_ctx: list[dict[str, Any]] = []
        for text in iter_activity_text_lines(
            path,
            backup_count=backup_count,
            include_rotated=include_rotated,
            newest_first=True,
        ):
            result.lines_total += 1
            event = _parse_line(text, re_redact=re_redact)
            if event is None:
                result.lines_bad += 1
                continue
            result.lines_ok += 1
            if is_probe_event(event):
                continue
            annotated = (
                annotate_event(event, config=cfg, recent=recent_ctx)
                if derive_severity
                else dict(event)
            )
            recent_ctx.append(annotated)
            if len(recent_ctx) > max(limit * 2, 64):
                recent_ctx = recent_ctx[: max(limit * 2, 64)]
            if not _passes_filters(
                annotated,
                since_dt=since_dt,
                blocked_only=blocked_only,
                profile=profile,
                event_type=event_type,
                min_severity=min_severity,
            ):
                continue
            matched_rev.append(annotated)
            if len(matched_rev) > limit:
                result.truncated = True
                matched_rev = matched_rev[:limit]
                break
        matched_rev.reverse()
        result.events = matched_rev
        return result

    # Unlimited: chronological full scan (incl. rotated).
    matched: list[dict[str, Any]] = []
    raw_ok: list[dict[str, Any]] = []
    for _line_no, event in iter_activity_lines(
        path,
        include_rotated=include_rotated,
        backup_count=backup_count,
        re_redact=re_redact,
    ):
        result.lines_total += 1
        if event is None:
            result.lines_bad += 1
            continue
        result.lines_ok += 1
        raw_ok.append(event)

    recent_full = [e for e in raw_ok if not is_probe_event(e)]
    for event in raw_ok:
        if is_probe_event(event):
            continue
        annotated = (
            annotate_event(event, config=cfg, recent=recent_full)
            if derive_severity
            else dict(event)
        )
        if not _passes_filters(
            annotated,
            since_dt=since_dt,
            blocked_only=blocked_only,
            profile=profile,
            event_type=event_type,
            min_severity=min_severity,
        ):
            continue
        matched.append(annotated)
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
