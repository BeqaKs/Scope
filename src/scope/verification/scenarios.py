"""Named verify scenarios — always temp fake HOME/workspace; never real credentials."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import UTC
from pathlib import Path
from typing import Any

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


def _parse_scalar(raw: str) -> Any:
    text = raw.strip()
    if not text:
        return ""
    if text == "[]":
        return []
    if text == "{}":
        return {}
    if text[0] in "\"'" and text[-1] == text[0] and len(text) >= 2:
        return text[1:-1]
    low = text.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in {"null", "~"}:
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _load_simple_yaml_mapping(text: str) -> dict[str, Any] | None:
    """Tiny YAML subset for scenario files (no PyYAML): keys, scalars, string lists."""
    data: dict[str, Any] = {}
    lines = text.splitlines()
    i = 0
    key_re = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$")
    while i < len(lines):
        raw = lines[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        if raw[:1].isspace():
            return None
        match = key_re.match(raw)
        if not match:
            return None
        key, rest = match.group(1), match.group(2)
        if rest == "" or rest == "|" or rest == ">":
            # Block list or empty → collect indented "- item" lines
            items: list[Any] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if not nxt.strip() or nxt.lstrip().startswith("#"):
                    i += 1
                    continue
                if not nxt[:1].isspace():
                    break
                item = nxt.strip()
                if item.startswith("- "):
                    items.append(_parse_scalar(item[2:]))
                    i += 1
                    continue
                # Non-list indented content unsupported
                return None
            data[key] = items
            continue
        data[key] = _parse_scalar(rest)
        i += 1
    return data


def _load_mapping(path: Path) -> dict[str, Any] | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None
    try:
        return _load_simple_yaml_mapping(text)
    except (TypeError, ValueError):
        return None


def _load_scenario(path: Path) -> ScenarioSpec | None:
    data = _load_mapping(path)
    if not data:
        return None
    name = str(data.get("name") or path.stem)
    probes_raw = data.get("require_probes") or []
    if not isinstance(probes_raw, list):
        probes_raw = []
    return ScenarioSpec(
        name=name,
        description=str(data.get("description") or ""),
        require_probes=[str(x) for x in probes_raw],
        include_network=bool(data.get("include_network", True)),
        source=str(data.get("source") or ("user" if "scenarios" in path.parts else "builtin")),
    )


def _iter_scenario_files(directory: Path) -> list[Path]:
    files: list[Path] = []
    for pattern in ("*.yaml", "*.yml", "*.json"):
        files.extend(directory.glob(pattern))
    return sorted({p.resolve(): p for p in files}.values(), key=lambda p: p.name)


def list_scenario_specs(*, user_dir: Path | None = None) -> list[ScenarioSpec]:
    specs: dict[str, ScenarioSpec] = {}
    if BUILTIN_DIR.is_dir():
        for path in _iter_scenario_files(BUILTIN_DIR):
            spec = _load_scenario(path)
            if spec:
                spec.source = "builtin"
                specs[spec.name] = spec
    if user_dir and user_dir.is_dir():
        for path in _iter_scenario_files(user_dir):
            spec = _load_scenario(path)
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
    from datetime import datetime

    payload: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(),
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
