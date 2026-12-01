"""macOS Seatbelt profile generation for Scope shell wraps."""

from __future__ import annotations

import os
from pathlib import Path

from scope.core.policy import DEFAULT_PROTECTED_RELATIVE, LOGIN_RC_NAMES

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
;; Read-only process info (self + others) so `ps` can show PPID/command without
;; granting file access to other processes' address spaces / task ports.
(allow process-info-pidinfo)
(allow process-info-pidpath)
(allow process-info-pidrusage)
(allow process-info-pidfileportinfo)
(allow process-info-pidfdinfo)
(allow process-info-listpids)
(allow process-info* (target same-sandbox))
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
  (literal "/bin/ps")
  (literal "/bin/pwd")
  (literal "/usr/bin/true")
  (literal "/usr/bin/env")
  (literal "/usr/bin/sandbox-exec")
  (literal "/usr/bin/curl")
  (literal "/usr/bin/nc")
  (literal "/usr/bin/ps")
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


def realpath(path: Path | str) -> Path:
    return Path(os.path.realpath(str(path)))


def render_profile(
    *,
    workspace: Path,
    home: Path,
    allow_network: bool = False,
    scratch_dir: Path | None = None,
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
    for rel in DEFAULT_PROTECTED_RELATIVE:
        p = realpath(home_r / rel)
        protected_denies.append(
            f'(deny file-read* file-write* file-link (subpath "{p}"))'
        )

    scratch = ""
    if scratch_dir is not None:
        scratch = f'(allow file-read* file-write* (subpath "{realpath(scratch_dir)}"))'

    network = "(allow network*)" if allow_network else "(deny network*)"

    text = PROFILE_TEMPLATE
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


def sandbox_exec_available() -> tuple[bool, str]:
    import shutil

    path = shutil.which("sandbox-exec")
    if not path:
        return False, "sandbox-exec not found"
    return True, path
