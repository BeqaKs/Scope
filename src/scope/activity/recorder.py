"""JSONL activity log — redacting; logging failures must not break development."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scope.activity.redact import redact_obj
from scope.core.models import EvidenceKind


class ActivityRecorder:
    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # pragma: no cover - extremely rare
            print(f"scope: activity log dir unavailable: {exc}", file=sys.stderr)

    def emit(
        self,
        event_type: str,
        *,
        evidence: EvidenceKind | str = EvidenceKind.OBSERVED,
        **fields: Any,
    ) -> None:
        """Append one event. Never raises to callers (logging fail-open)."""
        try:
            ev = evidence.value if isinstance(evidence, EvidenceKind) else str(evidence)
            record = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "type": event_type,
                "evidence": ev,
                **redact_obj(fields),
            }
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            print(f"scope: activity log write failed (continuing): {exc}", file=sys.stderr)
