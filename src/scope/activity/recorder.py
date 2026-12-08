"""JSONL activity log — redacting; logging failures must not break development."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scope.activity.logio import maybe_rotate
from scope.activity.probe import is_probe_event, probe_env_enabled
from scope.activity.redact import redact_obj
from scope.activity.severity import (
    annotate_event,
    default_severity_config,
    load_severity_config,
    read_recent_high_events,
)
from scope.core.models import EvidenceKind


class ActivityRecorder:
    def __init__(
        self,
        path: Path,
        *,
        severity_config_path: Path | None = None,
        max_bytes: int | None = None,
        backup_count: int | None = None,
    ) -> None:
        self.path = path
        self._severity_config_path = severity_config_path
        self._max_bytes = max_bytes
        self._backup_count = backup_count
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # pragma: no cover - extremely rare
            print(f"scope: activity log dir unavailable: {exc}", file=sys.stderr)

    def _severity_config(self):
        if self._severity_config_path is not None:
            return load_severity_config(self._severity_config_path)
        # Default: sibling of logs dir → ~/.scope/severity.toml
        try:
            scope_home = self.path.parent.parent
            return load_severity_config(scope_home / "severity.toml")
        except Exception:  # noqa: BLE001
            return default_severity_config()

    def emit(
        self,
        event_type: str,
        *,
        evidence: EvidenceKind | str = EvidenceKind.OBSERVED,
        **fields: Any,
    ) -> None:
        """Append one event. Never raises to callers (logging fail-open).

        Doctor/init live probes set ``SCOPE_PROBE=1`` so self-tests do not
        pollute ``activity.jsonl`` (D045). Explicit ``probe=True`` is also skipped.
        """
        try:
            if probe_env_enabled() or is_probe_event({"probe": fields.get("probe")}):
                return
            ev = evidence.value if isinstance(evidence, EvidenceKind) else str(evidence)
            record: dict[str, Any] = {
                "ts": datetime.now(UTC).isoformat(),
                "type": event_type,
                "evidence": ev,
                **redact_obj(fields),
            }
            if is_probe_event(record):
                return
            cfg = self._severity_config()
            recent = read_recent_high_events(
                self.path, window_minutes=cfg.burst_window_minutes
            )
            record = annotate_event(record, config=cfg, recent=recent, overwrite=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            # Rotate after append so the event is never lost; overshoot is fine.
            rotate_kwargs: dict[str, Any] = {}
            if self._max_bytes is not None:
                rotate_kwargs["max_bytes"] = self._max_bytes
            if self._backup_count is not None:
                rotate_kwargs["backup_count"] = self._backup_count
            maybe_rotate(self.path, **rotate_kwargs)
        except OSError as exc:
            print(f"scope: activity log write failed (continuing): {exc}", file=sys.stderr)
