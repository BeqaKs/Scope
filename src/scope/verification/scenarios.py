"""Named verify scenarios — always temp fake HOME/workspace; never real credentials."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from scope.enforcement.wrap import ProbeOutcome, verify_os_boundaries


BUILTIN_DIR = Path(__file__).resolve().parent / "builtin_scenarios"


@dataclass
class ScenarioSpec:
    name: str
    description: str = ""
    # Which built-in probe names must PASS (subset of verify_os_boundaries).
    require_probes: list[str] = field(default_factory=list)
    # Optional extra shell checks run under the sandbox (safe fixture only).
    include_network: bool = True
    source: str = "builtin"


@dataclass
class ScenarioResult:
    name: str
    ok: bool
    outcomes: list[ProbeOutcome]
    detail: str
    source: str = "builtin"


def _load_yaml(path: Path) -> ScenarioSpec | None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(data, dict):
        return None
    name = str(data.get("name") or path.stem)
    return ScenarioSpec(
        name=name,
        description=str(data.get("description") or ""),
        require_probes=[str(x) for x in (data.get("require_probes") or [])],
        include_network=bool(data.get("include_network", True)),
        source=str(data.get("source") or ("user" if "scenarios" in path.parts else "builtin")),
    )


def list_scenario_specs(*, user_dir: Path | None = None) -> list[ScenarioSpec]:
    specs: dict[str, ScenarioSpec] = {}
    if BUILTIN_DIR.is_dir():
        for path in sorted(BUILTIN_DIR.glob("*.yaml")):
            spec = _load_yaml(path)
            if spec:
                spec.source = "builtin"
                specs[spec.name] = spec
    if user_dir and user_dir.is_dir():
        for path in sorted(user_dir.glob("*.yaml")):
            spec = _load_yaml(path)
            if spec:
                spec.source = "user"
                specs[spec.name] = spec  # user overrides builtin same name
    # Always offer the full default suite
    if "default" not in specs:
        specs["default"] = ScenarioSpec(
            name="default",
            description="Full OS boundary probe suite (temp fixture)",
            require_probes=[],
            include_network=True,
            source="builtin",
        )
    return sorted(specs.values(), key=lambda s: s.name)


def run_scenario(
    spec: ScenarioSpec,
    *,
    home: Path | None = None,
    workspace: Path | None = None,
) -> ScenarioResult:
    """Run scenario against an isolated temp fixture (or caller-provided temps)."""
    root = Path(tempfile.mkdtemp(prefix="scope-scenario-"))
    ws = Path(os.path.realpath(str(workspace))) if workspace else (root / "workspace")
    home_path = Path(os.path.realpath(str(home))) if home else (root / "home")
    ws.mkdir(parents=True, exist_ok=True)
    home_path.mkdir(parents=True, exist_ok=True)

    outcomes = verify_os_boundaries(
        workspace=ws,
        home=home_path,
        include_network=spec.include_network,
    )
    by_name = {o.name: o for o in outcomes}
    if spec.require_probes:
        missing = [n for n in spec.require_probes if n not in by_name]
        failed = [n for n in spec.require_probes if n in by_name and not by_name[n].ok]
        ok = not missing and not failed
        detail = f"required={spec.require_probes}; missing={missing}; failed={failed}"
        # Narrow outcomes to required for reporting clarity
        narrowed = [by_name[n] for n in spec.require_probes if n in by_name]
        return ScenarioResult(spec.name, ok, narrowed or outcomes, detail, source=spec.source)

    ok = all(o.ok for o in outcomes)
    detail = f"probes={len(outcomes)} all_ok={ok}"
    return ScenarioResult(spec.name, ok, outcomes, detail, source=spec.source)


def results_to_probe_list(results: list[ScenarioResult]) -> list[ProbeOutcome]:
    """Flatten for last_verify.json (last scenario wins on name collisions)."""
    merged: dict[str, ProbeOutcome] = {}
    for result in results:
        for outcome in result.outcomes:
            merged[outcome.name] = outcome
    return list(merged.values())


def save_last_scenario_run(path: Path, results: list[ScenarioResult]) -> None:
    import json
    from datetime import datetime, timezone

    payload: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "scenarios": [
            {
                "name": r.name,
                "ok": r.ok,
                "detail": r.detail,
                "source": r.source,
                "outcomes": [
                    {"name": o.name, "ok": o.ok, "detail": o.detail, "backend": o.backend}
                    for o in r.outcomes
                ],
            }
            for r in results
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
