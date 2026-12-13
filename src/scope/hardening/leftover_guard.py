"""Detect and quarantine rogue ``zz_scope_path_guard`` site-packages leftovers.

A Dec 2026 cloud-agent incident planted ``zz_scope_path_guard.pth`` + ``.py``
into Homebrew / user / venv ``site-packages``. Python auto-imported the module
on every startup; the module overwrote ``~/.scope/hooks/run_*_guard`` with a
bare ``exit 0`` stub, neutering Scope while leaving hooks.json looking fine.

Scope never shipped those files. Install / repair / uninstall quarantine any
matches into a timestamped backup under ``~/.scope/backups/`` (move, do not
delete outside build dirs). Doctor fails loudly on leftovers or neutered
launchers while Scope is installed.
"""

from __future__ import annotations

import re
import shutil
import site
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from scope.config.paths import ScopePaths

LEFTOVER_STEM = "zz_scope_path_guard"
LEFTOVER_SUFFIXES = (".pth", ".py")

# Real launchers always exec the hook runner; uninstall stubs announce themselves.
_HOOK_RUNNER_MARKERS = (
    "scope.adapters.hook_runner",
    "SCOPE_PY=",
    "hook_runner",
)
_UNINSTALL_STUB_MARKERS = (
    "Scope uninstall stub",
    "allow-only so",
)

# Bare ``exit 0`` with almost nothing else (agent-junk neuter pattern).
_BARE_EXIT_RE = re.compile(
    r"(?m)^\s*(?:#!/[^\n]+\n)?(?:#.*\n)*\s*(?:exit\s+0|/bin/(?:true|echo)\b)",
)


@dataclass(frozen=True)
class LeftoverHit:
    path: Path
    kind: str  # pth | py | pyc


@dataclass(frozen=True)
class LauncherHealth:
    path: Path
    ok: bool
    detail: str
    neutered: bool = False
    uninstall_stub: bool = False


def _is_leftover_name(name: str) -> bool:
    base = name
    if base.endswith(".pyc"):
        # __pycache__/zz_scope_path_guard.cpython-314.pyc
        stem = base.split(".", 1)[0]
        return stem == LEFTOVER_STEM
    if base.endswith(LEFTOVER_SUFFIXES):
        return Path(base).stem == LEFTOVER_STEM
    return False


def _expand_glob(pattern: str) -> list[Path]:
    """Expand a path glob that may start with ``/`` or ``~``."""
    raw = str(Path(pattern).expanduser())
    if any(ch in raw for ch in "*?[]"):
        # Path.glob needs a relative pattern from a concrete parent.
        path = Path(raw)
        # Walk from filesystem root / home when absolute.
        if path.is_absolute():
            parts = path.parts
            # parts[0] is '/' on POSIX
            cur: list[Path] = [Path(parts[0])]
            for part in parts[1:]:
                nxt: list[Path] = []
                for root in cur:
                    if any(ch in part for ch in "*?[]"):
                        try:
                            nxt.extend(root.glob(part))
                        except OSError:
                            pass
                    else:
                        cand = root / part
                        if cand.exists():
                            nxt.append(cand)
                cur = nxt
            return cur
        return list(Path().glob(raw))
    p = Path(raw)
    return [p] if p.exists() else []


def candidate_site_packages(*, extra: list[Path] | None = None) -> list[Path]:
    """Best-effort list of site-packages dirs to scan (no chmod, read-only)."""
    found: list[Path] = []
    seen: set[str] = set()

    def add(p: Path | None) -> None:
        if p is None:
            return
        try:
            resolved = p.resolve()
        except OSError:
            resolved = p
        key = str(resolved)
        if key in seen:
            return
        if not p.is_dir():
            return
        seen.add(key)
        found.append(p)

    pkg_paths: list[str] = []
    if hasattr(site, "getsitepackages"):
        try:
            pkg_paths.extend(site.getsitepackages())
        except Exception:  # noqa: BLE001
            pass
    for raw in list(sys.path) + pkg_paths:
        if not raw:
            continue
        path = Path(raw)
        name = path.name
        if name in {"site-packages", "dist-packages"}:
            add(path)
        elif (path / "site-packages").is_dir():
            add(path / "site-packages")

    try:
        user = site.getusersitepackages()
    except Exception:  # noqa: BLE001
        user = None
    if isinstance(user, str):
        add(Path(user))

    # Common Homebrew + user layouts (may not be on this interpreter's sys.path).
    home = Path.home()
    for pattern in (
        "/opt/homebrew/lib/python*/site-packages",
        "/usr/local/lib/python*/site-packages",
        str(home / "Library" / "Python" / "*" / "lib" / "python" / "site-packages"),
        str(home / ".scope" / "runtime" / "lib" / "python*" / "site-packages"),
        str(home / ".local" / "lib" / "python*" / "site-packages"),
    ):
        for hit in _expand_glob(pattern):
            add(hit)

    if extra:
        for e in extra:
            add(e)
    return found


def find_leftover_path_guards(
    *,
    site_packages: list[Path] | None = None,
    extra: list[Path] | None = None,
) -> list[LeftoverHit]:
    """Return leftover ``zz_scope_path_guard*`` files under candidate site-packages."""
    hits: list[LeftoverHit] = []
    dirs = site_packages if site_packages is not None else candidate_site_packages(extra=extra)
    for sp in dirs:
        try:
            children = list(sp.iterdir())
        except OSError:
            continue
        for child in children:
            if child.is_file() and _is_leftover_name(child.name):
                kind = child.suffix.lstrip(".") or "file"
                hits.append(LeftoverHit(path=child, kind=kind))
            if child.is_dir() and child.name == "__pycache__":
                try:
                    for pyc in child.iterdir():
                        if pyc.is_file() and _is_leftover_name(pyc.name):
                            hits.append(LeftoverHit(path=pyc, kind="pyc"))
                except OSError:
                    continue
    # Stable, unique by resolved path.
    out: list[LeftoverHit] = []
    seen: set[str] = set()
    for hit in sorted(hits, key=lambda h: str(h.path)):
        try:
            key = str(hit.path.resolve())
        except OSError:
            key = str(hit.path)
        if key in seen:
            continue
        seen.add(key)
        out.append(hit)
    return out


def quarantine_leftover_path_guards(
    paths: ScopePaths,
    *,
    site_packages: list[Path] | None = None,
    extra: list[Path] | None = None,
    backup_root: Path | None = None,
) -> list[str]:
    """Move leftovers into ``~/.scope/backups/leftover-path-guard-<ts>/`` (no delete).

    Returns human-readable notes. Never chmods Homebrew/Python trees.
    """
    hits = find_leftover_path_guards(site_packages=site_packages, extra=extra)
    if not hits:
        return []

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    dest_root = backup_root or (paths.backups_dir / f"leftover-path-guard-{stamp}")
    dest_root.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []
    for hit in hits:
        src = hit.path
        # Preserve origin in the filename so recovery is obvious.
        safe = str(src).replace("/", "_").replace("\\", "_").lstrip("_")
        dest = dest_root / safe
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            notes.append(f"quarantined leftover {src} → {dest}")
        except OSError as exc:
            notes.append(f"FAILED to quarantine {src}: {exc}")
    return notes


def classify_launcher(path: Path) -> LauncherHealth:
    """Classify a ``run_*_guard`` launcher: healthy, uninstall stub, or neutered."""
    if not path.is_file():
        return LauncherHealth(path=path, ok=False, detail="missing launcher")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return LauncherHealth(path=path, ok=False, detail=f"unreadable: {exc}")

    if any(m in text for m in _HOOK_RUNNER_MARKERS):
        return LauncherHealth(path=path, ok=True, detail="ok: calls hook_runner")

    if any(m in text for m in _UNINSTALL_STUB_MARKERS):
        return LauncherHealth(
            path=path,
            ok=True,
            detail="ok: intentional uninstall allow-only stub (D051)",
            uninstall_stub=True,
        )

    stripped = text.strip()
    # Agent-junk pattern: shebang + exit 0 (optionally with chmod noise).
    if "exit 0" in text and not any(m in text for m in _HOOK_RUNNER_MARKERS):
        if len(stripped) < 200 or _BARE_EXIT_RE.match(stripped):
            return LauncherHealth(
                path=path,
                ok=False,
                detail=(
                    "NEUTERED launcher (exit 0 / no hook_runner) — likely "
                    f"zz_scope_path_guard leftover. Fix: scope repair. File: {path}"
                ),
                neutered=True,
            )

    return LauncherHealth(
        path=path,
        ok=False,
        detail=f"launcher does not call hook_runner: {path}",
        neutered=True,
    )


def launcher_names(paths: ScopePaths) -> list[str]:
    names = [
        "run_cursor_guard",
        "run_claude_guard",
        "run_codex_guard",
        "run_copilot_guard",
        "run_gemini_guard",
        "run_cline_guard",
        "run_kiro_guard",
        "run_devin_guard",
    ]
    hooks = paths.hooks_dir
    if hooks.is_dir():
        for child in hooks.iterdir():
            if child.is_file() and child.name.startswith("run_") and child.name.endswith("_guard"):
                if child.name not in names:
                    names.append(child.name)
    return names


def find_neutered_launchers(paths: ScopePaths) -> list[LauncherHealth]:
    """Return launchers that look neutered while present on disk."""
    bad: list[LauncherHealth] = []
    for name in launcher_names(paths):
        path = paths.hooks_dir / name
        if not path.is_file():
            continue
        health = classify_launcher(path)
        if health.neutered:
            bad.append(health)
    return bad


def cleanup_leftovers_and_report(paths: ScopePaths) -> list[str]:
    """Quarantine leftover .pth/.py modules; used by setup/repair/uninstall."""
    paths.ensure()
    notes = quarantine_leftover_path_guards(paths)
    return notes
