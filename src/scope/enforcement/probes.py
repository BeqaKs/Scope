"""Session probe results — status may only show enforced-verified when backed by these."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scope.config.paths import ScopePaths
from scope.enforcement.wrap import ProbeOutcome


def probe_cache_path(paths: ScopePaths) -> Path:
    return paths.scope_home / "last_verify.json"


def save_probe_results(paths: ScopePaths, outcomes: list[ProbeOutcome]) -> Path:
    paths.ensure()
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "outcomes": [
            {"name": o.name, "ok": o.ok, "detail": o.detail, "backend": o.backend}
            for o in outcomes
        ],
    }
    path = probe_cache_path(paths)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def load_probe_results(paths: ScopePaths) -> dict[str, Any] | None:
    path = probe_cache_path(paths)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def passed_probes(paths: ScopePaths) -> set[str]:
    data = load_probe_results(paths)
    if not data:
        return set()
    return {
        str(item["name"])
        for item in data.get("outcomes") or []
        if isinstance(item, dict) and item.get("ok") is True
    }
