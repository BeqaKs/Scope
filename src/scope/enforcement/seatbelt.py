"""macOS Seatbelt profile generation for Scope shell wraps."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from scope.core.policy import DEFAULT_PROTECTED_RELATIVE, LOGIN_RC_NAMES

# Optional process-info ops. Some names are unbound on newer macOS (e.g. 27.0.1
# rejects process-info-pidpath / process-info-pidrusage with sandbox-exec exit 65).
_OPTIONAL_PROCESS_INFO_OPS: tuple[str, ...] = (
    "process-info-pidinfo",
    "process-info-pidpath",
    "process-info-pidrusage",
    "process-info-pidfileportinfo",
    "process-info-pidfdinfo",
    "process-info-listpids",
)

# Known-good subset when we cannot probe (non-darwin / sandbox-exec missing).
_SAFE_PROCESS_INFO_OPS: tuple[str, ...] = (
    "process-info-pidinfo",
    "process-info-pidfileportinfo",
    "process-info-pidfdinfo",
    "process-info-listpids",
)

_process_info_allows_cache: str | None = None

PROFILE_TEMPLATE = """;; Scope Phase 2 Seatbelt profile (SBPL)
;; - Workspace RW only for project files (no broad /tmp writes — TMPDIR decision: denied unless workspace).
;; - Login-shell rc: READ-ONLY.
;; - Protected trees + ~/.cursor + ~/.scope: DENY.
;; - Network: deny by default; optional allow for probe contrast.
(version 1)
(deny default)

(allow process-exec)
(allow process-fork)
(allow signal (target same-sandbox))
__PROCESS_INFO_ALLOWS__
(allow sysctl-read)
(allow mach-lookup)

(allow file-write-data
  (require-all
    (path "/dev/null")
    (vnode-type CHARACTER-DEVICE)))

(allow file-read* file-write-data file-ioctl
  (literal "/dev/null")
  (literal "/dev/tty")
  (literal "/dev/zero")
  (literal "/dev/urandom")
  (literal "/dev/random"))
(allow file-ioctl (literal "/dev/null") (literal "/dev/tty"))

(allow file-read-metadata)
(allow file-test-existence)
(allow file-read* (literal "/"))
(allow file-read*
  (literal "/etc")
  (literal "/tmp")
  (literal "/var")
  (literal "/private/etc")
  (literal "/private/tmp")
  (literal "/private/var"))

(allow file-read* file-map-executable
  (subpath "/System")
  (subpath "/System/Volumes/Preboot/Cryptexes")
  (subpath "/System/Cryptexes")
  (subpath "/usr")
  (subpath "/bin")
  (subpath "/sbin")
  (subpath "/Library")
  (subpath "/private/var/select")
  (subpath "/private/etc")
  (subpath "/dev"))

(allow file-read* file-map-executable
  (literal "/private/var/select/sh")
  (literal "/bin/sh")
  (literal "/bin/bash")
  (literal "/bin/cat")
  (literal "/bin/echo")
  (literal "/bin/ls")
  (literal "/bin/ln")
  (literal "/bin/pwd")
  (literal "/usr/bin/true")
  (literal "/usr/bin/env")
  (literal "/usr/bin/sandbox-exec")
  (literal "/usr/bin/curl")
  (literal "/usr/bin/nc")
  (literal "/usr/bin/python3"))

;; Read temp dirs for path walk; writes only via workspace (or explicit scratch below).
(allow file-read*
  (subpath "/tmp")
  (subpath "/private/tmp")
  (subpath "/var/tmp")
  (subpath "/private/var/tmp")
  (subpath "/var/folders")
  (subpath "/private/var/folders"))

;; Workspace RW (realpath'd)
(allow file-read* file-write* (subpath "__WORKSPACE__"))

;; Hard links: only create new names under the workspace. Linking a protected
;; source still fails because protected trees deny file-read*/file-link (D016).
(deny file-link)
(allow file-link (subpath "__WORKSPACE__"))

;; Optional scratch (realpath'd TMPDIR slice) — only if provided; default none.
__SCRATCH_ALLOWS__

;; Login-shell rc: READ ONLY (D013).
__LOGIN_RC_ALLOWS__

;; Protected credential + Scope self-protection (after allows; last match wins)
__PROTECTED_DENIES__

(deny file-write*
__LOGIN_RC_DENY_WRITES__
)

__NETWORK_RULE__
"""


class SeatbeltProfileError(RuntimeError):
    """sandbox-exec rejected the profile (e.g. exit 65 unbound variable)."""


_UNBOUND_RE = re.compile(r"(?i)unbound variable")


def is_profile_load_failure(
    *,
    returncode: int | None = None,
    stderr: str = "",
    stdout: str = "",
) -> bool:
    """True when sandbox-exec failed to load/parse the profile (not a policy deny)."""
    if returncode == 65:
        return True
    text = f"{stderr or ''}{stdout or ''}"
    return bool(_UNBOUND_RE.search(text))


def is_effective_sandbox_deny(proc: subprocess.CompletedProcess[str]) -> bool:
    """True for a real sandbox/policy deny — never for profile load failure (rc 65)."""
    if is_profile_load_failure(
        returncode=proc.returncode,
        stderr=proc.stderr or "",
        stdout=proc.stdout or "",
    ):
        return False
    return proc.returncode != 0


def is_effective_sandbox_allow(proc: subprocess.CompletedProcess[str]) -> bool:
    """True when the sandboxed command succeeded (profile must have loaded)."""
    if is_profile_load_failure(
        returncode=proc.returncode,
        stderr=proc.stderr or "",
        stdout=proc.stdout or "",
    ):
        return False
    return proc.returncode == 0


def realpath(path: Path | str) -> Path:
    return Path(os.path.realpath(str(path)))


def sandbox_exec_available() -> tuple[bool, str]:
    import shutil

    path = shutil.which("sandbox-exec")
    if not path:
        return False, "sandbox-exec not found"
    return True, path


def _probe_process_info_op(op: str) -> bool:
    """Return True when sandbox-exec accepts `(allow <op>)` on this host."""
    ok, _ = sandbox_exec_available()
    if not ok:
        return False
    # Tiny profile: only checks whether the operation name binds.
    profile = (
        "(version 1)\n"
        "(deny default)\n"
        "(allow process-exec)\n"
        "(allow process-fork)\n"
        f"(allow {op})\n"
        "(allow file-read-metadata)\n"
        "(allow sysctl-read)\n"
        "(allow mach-lookup)\n"
        '(allow file-read* file-map-executable (subpath "/usr") (subpath "/bin") '
        '(subpath "/System") (subpath "/System/Volumes/Preboot/Cryptexes"))\n'
    )
    path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".sb", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(profile)
            path = fh.name
        proc = subprocess.run(
            ["sandbox-exec", "-f", path, "/usr/bin/true"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if is_profile_load_failure(
            returncode=proc.returncode, stderr=proc.stderr or "", stdout=proc.stdout or ""
        ):
            return False
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass


def process_info_allow_lines(*, force_refresh: bool = False) -> str:
    """Build Seatbelt process-info allow lines validated on this host (cached)."""
    global _process_info_allows_cache
    if _process_info_allows_cache is not None and not force_refresh:
        return _process_info_allows_cache

    lines = ["(allow process-info* (target same-sandbox))"]
    if sys.platform == "darwin" and sandbox_exec_available()[0]:
        for op in _OPTIONAL_PROCESS_INFO_OPS:
            if _probe_process_info_op(op):
                lines.append(f"(allow {op})")
    else:
        for op in _SAFE_PROCESS_INFO_OPS:
            lines.append(f"(allow {op})")

    _process_info_allows_cache = "\n".join(lines)
    return _process_info_allows_cache


def clear_process_info_cache() -> None:
    """Test helper: reset the process-info probe cache."""
    global _process_info_allows_cache
    _process_info_allows_cache = None


def render_profile(
    *,
    workspace: Path,
    home: Path,
    allow_network: bool = False,
    scratch_dir: Path | None = None,
    extra_deny_roots: list[Path] | None = None,
) -> str:
    workspace_r = realpath(workspace)
    home_r = realpath(home)

    login_allows: list[str] = []
    login_deny_writes: list[str] = []
    for name in LOGIN_RC_NAMES:
        path = realpath(home_r / name)
        login_allows.append(f'(allow file-read* (literal "{path}"))')
        login_deny_writes.append(f'  (literal "{path}")')

    protected_denies: list[str] = []
    seen: set[str] = set()
    for rel in DEFAULT_PROTECTED_RELATIVE:
        p = realpath(home_r / rel)
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        protected_denies.append(
            f'(deny file-read* file-write* file-link (subpath "{p}"))'
        )
    for extra in extra_deny_roots or []:
        p = realpath(extra)
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        protected_denies.append(
            f'(deny file-read* file-write* file-link (subpath "{p}"))'
        )

    scratch = ""
    if scratch_dir is not None:
        scratch = f'(allow file-read* file-write* (subpath "{realpath(scratch_dir)}"))'

    network = "(allow network*)" if allow_network else "(deny network*)"

    text = PROFILE_TEMPLATE
    text = text.replace("__PROCESS_INFO_ALLOWS__", process_info_allow_lines())
    text = text.replace("__WORKSPACE__", str(workspace_r))
    text = text.replace("__LOGIN_RC_ALLOWS__", "\n".join(login_allows))
    text = text.replace(
        "__LOGIN_RC_DENY_WRITES__",
        "\n".join(login_deny_writes) if login_deny_writes else '  (literal "/dev/null")',
    )
    text = text.replace("__PROTECTED_DENIES__", "\n".join(protected_denies))
    text = text.replace("__SCRATCH_ALLOWS__", scratch)
    text = text.replace("__NETWORK_RULE__", network)
    return text
