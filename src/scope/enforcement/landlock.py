"""Linux Landlock backend for Scope shell wraps."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
from pathlib import Path

from scope.core.policy import LOGIN_RC_NAMES

if sys.platform != "linux":  # pragma: no cover
    raise OSError("Landlock backend is Linux-only")

_SYS_landlock_create_ruleset = 444
_SYS_landlock_add_rule = 445
_SYS_landlock_restrict_self = 446
_LANDLOCK_RULE_PATH_BENEATH = 1
_PR_SET_NO_NEW_PRIVS = 38

_ACCESS = {n: 1 << i for i, n in enumerate([
    "EXECUTE", "WRITE_FILE", "READ_FILE", "READ_DIR", "REMOVE_DIR", "REMOVE_FILE",
    "MAKE_CHAR", "MAKE_DIR", "MAKE_REG", "MAKE_SOCK", "MAKE_FIFO", "MAKE_BLOCK",
    "MAKE_SYM", "REFER", "TRUNCATE",
])}
_ALL_FS = sum(_ACCESS.values())
_READ = _ACCESS["EXECUTE"] | _ACCESS["READ_FILE"] | _ACCESS["READ_DIR"]
_WRITE = _READ | _ACCESS["WRITE_FILE"] | _ACCESS["REMOVE_FILE"] | _ACCESS["REMOVE_DIR"] | _ACCESS["MAKE_REG"] | _ACCESS["MAKE_DIR"] | _ACCESS["MAKE_SYM"] | _ACCESS["TRUNCATE"] | _ACCESS["REFER"]


class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64)]


class _PathBeneathAttr(ctypes.Structure):
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def landlock_available() -> tuple[bool, str]:
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        ver = libc.syscall(_SYS_landlock_create_ruleset, None, 0, 1 << 0)
        if ver < 0:
            return False, f"landlock version probe failed errno={ctypes.get_errno()}"
        return True, f"landlock ABI {ver}"
    except OSError as exc:
        return False, str(exc)


def apply_policy(
    *,
    workspace: Path,
    home: Path,
    readonly_extra: list[Path] | None = None,
) -> None:
    """Restrict current process: RW workspace; RO system + login rc; no broad $HOME.

    Custom protect **block** rules outside the workspace are already denied
    (``$HOME`` is not allowlisted). Landlock cannot carve deny exceptions out of
    an allowed workspace subtree — in-workspace custom paths rely on hook policy
    (and Seatbelt on macOS). Warn rules are hook-only.
    """
    workspace = workspace.resolve()
    home = home.resolve()
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    attr = _RulesetAttr(_ALL_FS, 0)
    ruleset_fd = libc.syscall(
        _SYS_landlock_create_ruleset, ctypes.byref(attr), ctypes.sizeof(attr), 0
    )
    if ruleset_fd < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset")

    def allow(path: Path, access: int) -> None:
        # Landlock path_beneath requires a directory (EINVAL on regular files).
        if not path.exists() or not path.is_dir():
            return
        pfd = os.open(str(path), os.O_PATH | os.O_CLOEXEC)
        try:
            pb = _PathBeneathAttr(access, pfd)
            rc = libc.syscall(
                _SYS_landlock_add_rule, ruleset_fd, _LANDLOCK_RULE_PATH_BENEATH, ctypes.byref(pb), 0
            )
            if rc != 0:
                raise OSError(ctypes.get_errno(), f"landlock_add_rule:{path}")
        finally:
            os.close(pfd)

    for system_path in (
        Path("/usr"), Path("/lib"), Path("/lib64"), Path("/bin"), Path("/sbin"),
        Path("/etc"), Path("/proc"), Path("/dev"), Path("/sys"),
    ):
        allow(system_path, _READ)
    allow(workspace, _WRITE)
    # Do NOT allow $HOME: that would also allow ~/.ssh. Login-rc RO file
    # granularity is Seatbelt/macOS (D013); Landlock stays directory-scoped.
    _ = (home, LOGIN_RC_NAMES)  # documented intentional non-use on Linux
    for extra in readonly_extra or []:
        allow(Path(extra), _READ)

    if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl(NO_NEW_PRIVS)")
    if libc.syscall(_SYS_landlock_restrict_self, ruleset_fd, 0) != 0:
        raise OSError(ctypes.get_errno(), "landlock_restrict_self")
    os.close(ruleset_fd)
