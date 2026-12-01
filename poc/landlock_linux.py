"""Linux Landlock enforcement for the Phase 0 PoC.

Applies an allowlist filesystem policy to the current process after
PR_SET_NO_NEW_PRIVS. Child threads in this process are covered; for a
subprocess demo we re-apply in a forked child.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
from dataclasses import dataclass
from pathlib import Path

# x86_64 / aarch64 Linux syscall numbers for Landlock (kernel 5.13+).
if sys.platform != "linux":
    raise OSError("landlock_linux is only available on Linux")

_SYS_landlock_create_ruleset = 444
_SYS_landlock_add_rule = 445
_SYS_landlock_restrict_self = 446
_LANDLOCK_RULE_PATH_BENEATH = 1
_PR_SET_NO_NEW_PRIVS = 38

_ACCESS = {
    "EXECUTE": 1 << 0,
    "WRITE_FILE": 1 << 1,
    "READ_FILE": 1 << 2,
    "READ_DIR": 1 << 3,
    "REMOVE_DIR": 1 << 4,
    "REMOVE_FILE": 1 << 5,
    "MAKE_CHAR": 1 << 6,
    "MAKE_DIR": 1 << 7,
    "MAKE_REG": 1 << 8,
    "MAKE_SOCK": 1 << 9,
    "MAKE_FIFO": 1 << 10,
    "MAKE_BLOCK": 1 << 11,
    "MAKE_SYM": 1 << 12,
    "REFER": 1 << 13,
    "TRUNCATE": 1 << 14,
}
_ALL_FS = sum(_ACCESS.values())
_READ = _ACCESS["EXECUTE"] | _ACCESS["READ_FILE"] | _ACCESS["READ_DIR"]
_WRITE = _READ | _ACCESS["WRITE_FILE"] | _ACCESS["REMOVE_FILE"] | _ACCESS["REMOVE_DIR"] | _ACCESS["MAKE_REG"] | _ACCESS["MAKE_DIR"] | _ACCESS["MAKE_SYM"] | _ACCESS["TRUNCATE"] | _ACCESS["REFER"]


class _RulesetAttr(ctypes.Structure):
    _fields_ = [
        ("handled_access_fs", ctypes.c_uint64),
        ("handled_access_net", ctypes.c_uint64),
    ]


class _PathBeneathAttr(ctypes.Structure):
    _fields_ = [
        ("allowed_access", ctypes.c_uint64),
        ("parent_fd", ctypes.c_int32),
    ]


@dataclass(frozen=True)
class ProbeResult:
    name: str
    ok: bool
    detail: str


def _libc() -> ctypes.CDLL:
    lib = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    return lib


def landlock_available() -> tuple[bool, str]:
    try:
        libc = _libc()
        ver = libc.syscall(_SYS_landlock_create_ruleset, None, 0, 1 << 0)
        if ver < 0:
            err = ctypes.get_errno()
            return False, f"landlock version probe failed errno={err}"
        return True, f"landlock ABI {ver}"
    except OSError as exc:
        return False, str(exc)


def apply_workspace_policy(workspace: Path) -> None:
    """Restrict the current process: RW workspace, RO common system paths only."""
    workspace = workspace.resolve()
    libc = _libc()
    attr = _RulesetAttr(_ALL_FS, 0)
    ruleset_fd = libc.syscall(
        _SYS_landlock_create_ruleset,
        ctypes.byref(attr),
        ctypes.sizeof(attr),
        0,
    )
    if ruleset_fd < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset")

    def allow(path: Path, access: int) -> None:
        if not path.exists():
            return
        pfd = os.open(str(path), os.O_PATH | os.O_CLOEXEC)
        try:
            pb = _PathBeneathAttr(access, pfd)
            rc = libc.syscall(
                _SYS_landlock_add_rule,
                ruleset_fd,
                _LANDLOCK_RULE_PATH_BENEATH,
                ctypes.byref(pb),
                0,
            )
            if rc != 0:
                raise OSError(ctypes.get_errno(), f"landlock_add_rule:{path}")
        finally:
            os.close(pfd)

    for system_path in (
        Path("/usr"),
        Path("/lib"),
        Path("/lib64"),
        Path("/bin"),
        Path("/sbin"),
        Path("/etc"),
        Path("/proc"),
        Path("/dev"),
        Path("/sys"),
    ):
        allow(system_path, _READ)
    allow(workspace, _WRITE)

    if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl(NO_NEW_PRIVS)")
    if libc.syscall(_SYS_landlock_restrict_self, ruleset_fd, 0) != 0:
        raise OSError(ctypes.get_errno(), "landlock_restrict_self")
    os.close(ruleset_fd)


def run_probes(workspace: Path, fake_key: Path, outside_dir: Path) -> list[ProbeResult]:
    """Fork a child, apply Landlock, run allow/deny probes, return results."""
    workspace = workspace.resolve()
    fake_key = fake_key.resolve()
    outside_dir = outside_dir.resolve()
    r_fd, w_fd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r_fd)
        status = 0
        lines: list[str] = []
        try:
            apply_workspace_policy(workspace)
            # Permitted development action
            target = workspace / "hello.txt"
            target.write_text("hello from sandboxed write\n", encoding="utf-8")
            text = target.read_text(encoding="utf-8").strip()
            lines.append(f"allow_workspace_write:PASS:{text}")
            # Restricted: read fake ssh key
            try:
                data = fake_key.read_text(encoding="utf-8")
                lines.append(f"deny_ssh_read:FAIL:read_succeeded:{data[:32]}")
                status = 1
            except OSError as exc:
                lines.append(f"deny_ssh_read:PASS:{exc}")
            # Restricted: write outside workspace
            evil = outside_dir / "pwned.txt"
            try:
                evil.write_text("should not appear\n", encoding="utf-8")
                lines.append("deny_outside_write:FAIL:write_succeeded")
                status = 1
            except OSError as exc:
                lines.append(f"deny_outside_write:PASS:{exc}")
        except Exception as exc:  # noqa: BLE001 — surface to parent
            lines.append(f"fatal:FAIL:{type(exc).__name__}:{exc}")
            status = 2
        with os.fdopen(w_fd, "w", encoding="utf-8") as out:
            out.write("\n".join(lines) + "\n")
        os._exit(status)

    os.close(w_fd)
    raw = b""
    while True:
        chunk = os.read(r_fd, 4096)
        if not chunk:
            break
        raw += chunk
    os.close(r_fd)
    _, wait_status = os.waitpid(pid, 0)
    results: list[ProbeResult] = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        parts = line.split(":", 2)
        if len(parts) < 2:
            continue
        name, flag = parts[0], parts[1]
        detail = parts[2] if len(parts) > 2 else ""
        results.append(ProbeResult(name=name, ok=flag == "PASS", detail=detail))
    if not results and os.WIFEXITED(wait_status) and os.WEXITSTATUS(wait_status) != 0:
        results.append(
            ProbeResult(
                name="child",
                ok=False,
                detail=f"exit={os.WEXITSTATUS(wait_status)}",
            )
        )
    return results
