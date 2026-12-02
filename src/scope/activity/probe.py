"""Probe / self-test markers — doctor/init hooks must not pollute activity.jsonl."""

from __future__ import annotations

import os
from typing import Any

PROBE_ENV = "SCOPE_PROBE"


def probe_env_enabled() -> bool:
    raw = os.environ.get(PROBE_ENV, "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def is_probe_event(event: dict[str, Any] | None) -> bool:
    """True for events tagged as self-test / doctor probes (ignore in feeds)."""
    if not event or not isinstance(event, dict):
        return False
    if event.get("probe") is True:
        return True
    if str(event.get("probe") or "").strip().lower() in {"1", "true", "yes"}:
        return True
    if str(event.get("scope_probe") or "").strip().lower() in {"1", "true", "yes"}:
        return True
    return False
