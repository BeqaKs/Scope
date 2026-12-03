"""Hardlink preflight: detect workspace paths that alias protected inodes.

Path-based OS sandboxes (Seatbelt/Landlock) may still allow *reading* a
pre-existing hard link whose directory entry sits under the workspace.
Creation of new links from protected trees is denied by the OS wrap where
possible; this module closes the residual gap for links made *before* the
sandbox starts.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from scope.config.profiles import Profile, ProfileName, get_profile
from scope.core.policy import AGENT_CONFIG_PROTECTED_RELATIVE, DEFAULT_PROTECTED_RELATIVE

# Cheap scan bounds — never hang on huge trees.
MAX_WORKSPACE_FILES = 5_000
MAX_PROTECTED_FILES = 2_000
SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
        ".scope",
        "dist",
        "build",
        ".next",
        "target",
    }
)


@dataclass(frozen=True)
class HardlinkHit:
    workspace_path: Path
    protected_path: Path
    st_dev: int
    st_ino: int
    nlink: int


@dataclass
class HardlinkScanResult:
    hits: list[HardlinkHit] = field(default_factory=list)
    workspace_files_seen: int = 0
    protected_files_seen: int = 0
    truncated: bool = False
    detail: str = ""


def _is_regular_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


def _walk_files(root: Path, *, limit: int) -> tuple[list[Path], bool]:
    found: list[Path] = []
    truncated = False
    if not root.exists():
        return found, False
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIR_NAMES and not d.startswith(".cache")]
        for name in filenames:
            path = Path(dirpath) / name
            if not _is_regular_file(path):
                continue
            found.append(path)
            if len(found) >= limit:
                return found, True
    return found, truncated


def index_protected_inodes(*, home: Path, workspace: Path) -> tuple[dict[tuple[int, int], Path], int, bool]:
    """Map (st_dev, st_ino) → one protected path (capped)."""
    home = home.expanduser().resolve()
    workspace = workspace.expanduser().resolve()
    roots: list[Path] = [home / rel for rel in DEFAULT_PROTECTED_RELATIVE]
    roots.extend(home / rel for rel in AGENT_CONFIG_PROTECTED_RELATIVE)
    # Standalone credential-ish files under $HOME
    roots.append(home / ".env")
    # .env immediately outside the workspace (common project-adjacent secret)
    parent_env = workspace.parent / ".env"
    if parent_env != home / ".env":
        roots.append(parent_env)

    index: dict[tuple[int, int], Path] = {}
    seen = 0
    truncated = False
    for root in roots:
        if not root.exists():
            continue
        if root.is_file() and not root.is_symlink():
            try:
                st = root.stat()
            except OSError:
                continue
            if st.st_nlink >= 1:
                index.setdefault((st.st_dev, st.st_ino), root)
                seen += 1
            if seen >= MAX_PROTECTED_FILES:
                return index, seen, True
            continue
        if not root.is_dir():
            continue
        files, hit_cap = _walk_files(root, limit=MAX_PROTECTED_FILES - seen)
        for path in files:
            try:
                st = path.stat()
            except OSError:
                continue
            index.setdefault((st.st_dev, st.st_ino), path)
            seen += 1
            if seen >= MAX_PROTECTED_FILES:
                return index, seen, True
        if hit_cap:
            truncated = True
            break
    return index, seen, truncated


def scan_workspace_hardlinks(
    *,
    workspace: Path,
    home: Path,
) -> HardlinkScanResult:
    """Find workspace regular files that share an inode with a protected file."""
    workspace = workspace.expanduser().resolve()
    home = home.expanduser().resolve()
    protected, prot_seen, prot_trunc = index_protected_inodes(home=home, workspace=workspace)
    result = HardlinkScanResult(protected_files_seen=prot_seen, truncated=prot_trunc)
    if not protected:
        result.detail = "no protected inodes indexed"
        return result

    files, ws_trunc = _walk_files(workspace, limit=MAX_WORKSPACE_FILES)
    result.workspace_files_seen = len(files)
    result.truncated = result.truncated or ws_trunc
    for path in files:
        try:
            st = path.stat()
        except OSError:
            continue
        if st.st_nlink <= 1:
            continue
        key = (st.st_dev, st.st_ino)
        if key in protected:
            result.hits.append(
                HardlinkHit(
                    workspace_path=path,
                    protected_path=protected[key],
                    st_dev=st.st_dev,
                    st_ino=st.st_ino,
                    nlink=st.st_nlink,
                )
            )
    if result.hits:
        result.detail = f"{len(result.hits)} hardlink alias(es) to protected files"
    elif result.truncated:
        result.detail = "scan truncated; no hits in scanned subset"
    else:
        result.detail = "clean"
    return result


@dataclass(frozen=True)
class HardlinkPreflightDecision:
    action: str  # "allow" | "warn" | "refuse"
    result: HardlinkScanResult
    profile: ProfileName
    messages: list[str]


def decide_hardlink_preflight(
    *,
    workspace: Path,
    home: Path,
    profile: Profile | ProfileName | str | None = None,
) -> HardlinkPreflightDecision:
    if profile is None:
        prof = get_profile(ProfileName.BALANCED)
    elif isinstance(profile, Profile):
        prof = profile
    else:
        prof = get_profile(profile)

    result = scan_workspace_hardlinks(workspace=workspace, home=home)
    if not result.hits:
        return HardlinkPreflightDecision(
            action="allow",
            result=result,
            profile=prof.name,
            messages=[],
        )

    mode = prof.hardlink_preflight
    msgs = [
        f"{hit.workspace_path} ↔ {hit.protected_path} (nlink={hit.nlink})"
        for hit in result.hits[:10]
    ]
    if len(result.hits) > 10:
        msgs.append(f"…and {len(result.hits) - 10} more")
    if mode == "refuse":
        return HardlinkPreflightDecision(
            action="refuse",
            result=result,
            profile=prof.name,
            messages=msgs,
        )
    return HardlinkPreflightDecision(
        action="warn",
        result=result,
        profile=prof.name,
        messages=msgs,
    )
