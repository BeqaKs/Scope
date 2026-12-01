"""Standardized activity events across adapters (adapter field required)."""

from __future__ import annotations

from typing import Any

from scope.activity.recorder import ActivityRecorder
from scope.adapters.base import AdapterId
from scope.config.paths import ScopePaths
from scope.core.models import EvidenceKind


def emit_adapter_event(
    paths: ScopePaths,
    event_type: str,
    *,
    adapter: AdapterId | str,
    evidence: EvidenceKind | str = EvidenceKind.OBSERVED,
    **fields: Any,
) -> None:
    """Append one activity.jsonl record with a mandatory adapter field."""
    aid = adapter.value if isinstance(adapter, AdapterId) else str(adapter)
    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        event_type,
        evidence=evidence,
        adapter=aid,
        **fields,
    )
