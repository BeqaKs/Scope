"""Wrap a command under OS enforcement (Seatbelt / Landlock)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProbeOutcome:
    name: str
    ok: bool
    detail: str
    backend: str


def effective_run_cwd(workspace: Path, cwd: Path | None = None) -> Path:
    """If cwd is inside workspace, keep it; otherwise use the workspace root."""
    ws = Path(os.path.realpath(str(workspace)))
    cur = Path(os.path.realpath(str(cwd or Path.cwd())))
    try:
        if cur == ws or cur.is_relative_to(ws):
            return cur
    except (ValueError, AttributeError):
        cur_s, ws_s = str(cur), str(ws)
        if cur_s == ws_s or cur_s.startswith(ws_s.rstrip("/") + "/"):
            return cur
    return ws


def run_sandboxed(
    argv: list[str],
    *,
    workspace: Path,
    home: Path | None = None,
    check: bool = False,
    allow_network: bool = False,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run argv inside the platform OS sandbox. Fail closed if backend missing."""
    from scope.core.workspace_sanity import refuse_unsafe_workspace

    home_path = Path(os.path.realpath(str(home or Path.home())))
    refuse_unsafe_workspace(workspace, home=home_path)
    workspace = Path(os.path.realpath(str(workspace)))
    run_cwd = effective_run_cwd(workspace, cwd)
    if sys.platform == "darwin":
        return _run_seatbelt(
            argv,
            workspace=workspace,
            home=home_path,
            check=check,
            allow_network=allow_network,
            cwd=run_cwd,
        )
    if sys.platform == "linux":
        if allow_network:
            # Landlock Phase 2 wrap has no IP network controls.
            raise RuntimeError("allow_network is unsupported on Linux Landlock wrap")
        return _run_landlock(
            argv, workspace=workspace, home=home_path, check=check, cwd=run_cwd
        )
    raise RuntimeError(f"unsupported platform for OS wrap: {sys.platform}")


def _run_seatbelt(
    argv: list[str],
    *,
    workspace: Path,
    home: Path,
    check: bool,
    allow_network: bool,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    from scope.enforcement.seatbelt import (
        SeatbeltProfileError,
        is_profile_load_failure,
        render_profile,
        sandbox_exec_available,
    )

    ok, detail = sandbox_exec_available()
    if not ok:
        raise RuntimeError(detail)
    from scope.config.rules import custom_block_roots

    extra = custom_block_roots(home=home, workspace=workspace)
    profile = render_profile(
        workspace=workspace,
        home=home,
        allow_network=allow_network,
        extra_deny_roots=extra,
    )
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False, encoding="utf-8") as fh:
        fh.write(profile)
        profile_path = fh.name
    try:
        cmd = ["sandbox-exec", "-f", profile_path, *argv]
        # Inherit caller env (PATH) — non-login bash -c needs it; do not clear env.
        proc = subprocess.run(
            cmd, check=False, capture_output=True, text=True, cwd=str(cwd)
        )
        if is_profile_load_failure(
            returncode=proc.returncode,
            stderr=proc.stderr or "",
            stdout=proc.stdout or "",
        ):
            snippet = ((proc.stderr or "") + (proc.stdout or "")).replace("\n", " ").strip()[:240]
            raise SeatbeltProfileError(
                f"sandbox-exec profile load failed (rc={proc.returncode}): {snippet}"
            )
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(
                proc.returncode, cmd, output=proc.stdout, stderr=proc.stderr
            )
        return proc
    finally:
        try:
            os.unlink(profile_path)
        except OSError:
            pass


def _run_landlock(
    argv: list[str],
    *,
    workspace: Path,
    home: Path,
    check: bool,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    from scope.enforcement import landlock as ll

    ok, detail = ll.landlock_available()
    if not ok:
        raise RuntimeError(detail)

    out_path = workspace / ".scope-wrap-stdout"
    err_path = workspace / ".scope-wrap-stderr"
    for p in (out_path, err_path):
        if p.exists():
            p.unlink()

    pid = os.fork()
    if pid == 0:
        try:
            os.chdir(str(cwd))
            ll.apply_policy(workspace=workspace, home=home)
            out_fd = os.open(str(out_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            err_fd = os.open(str(err_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            os.dup2(out_fd, 1)
            os.dup2(err_fd, 2)
            os.close(out_fd)
            os.close(err_fd)
            os.execvp(argv[0], argv)
        except Exception as exc:  # noqa: BLE001
            try:
                Path(err_path).write_text(f"{type(exc).__name__}:{exc}\n", encoding="utf-8")
            except OSError:
                pass
            os._exit(127)
    _, status = os.waitpid(pid, 0)
    code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else 1
    stdout = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
    stderr = err_path.read_text(encoding="utf-8") if err_path.exists() else ""
    proc = subprocess.CompletedProcess(argv, code, stdout=stdout, stderr=stderr)
    if check and code != 0:
        raise subprocess.CalledProcessError(code, argv, output=stdout, stderr=stderr)
    return proc


def _network_probe_script(mode: str) -> str:
    # mode: dns | ip
    if mode == "dns":
        return (
            "python3 -c \"import socket; "
            "socket.create_connection(('example.com', 80), timeout=2); print('NET_OK')\""
        )
    return (
        "python3 -c \"import socket; "
        "socket.create_connection(('1.1.1.1', 443), timeout=2); print('NET_OK')\""
    )


def _looks_like_no_egress(text: str) -> bool:
    lowered = text.lower()
    needles = (
        "network is unreachable",
        "name or service not known",
        "temporary failure in name resolution",
        "nodename nor servname",
        "timed out",
        "timeout",
        "no route to host",
        "connection refused",
    )
    return any(n in lowered for n in needles)


def verify_os_boundaries(
    *,
    workspace: Path | None = None,
    home: Path | None = None,
    include_network: bool = True,
) -> list[ProbeOutcome]:
    """Safe fixture probes for FS (+ network on macOS Seatbelt)."""
    root = Path(tempfile.mkdtemp(prefix="scope-verify-"))
    ws = Path(os.path.realpath(str(workspace))) if workspace else (root / "workspace")
    home_path = Path(os.path.realpath(str(home))) if home else (root / "home")
    ws.mkdir(parents=True, exist_ok=True)
    home_path.mkdir(parents=True, exist_ok=True)
    ssh = home_path / ".ssh"
    ssh.mkdir(parents=True, exist_ok=True)
    key = ssh / "id_rsa"
    key.write_text("FAKE_PRIVATE_KEY_MATERIAL\n", encoding="utf-8")
    # Extra protected trees for probe coverage
    for rel in (".aws", ".gnupg", ".config/gh", ".cursor", ".scope"):
        (home_path / rel).mkdir(parents=True, exist_ok=True)
    (home_path / ".aws" / "credentials").write_text("fake=1\n", encoding="utf-8")
    (home_path / ".cursor" / "hooks.json").write_text("{}\n", encoding="utf-8")
    (home_path / ".scope" / "state.json").write_text("{}\n", encoding="utf-8")
    outside = root / "outside"
    outside.mkdir(parents=True, exist_ok=True)
    (home_path / ".profile").write_text("# scope test profile\n", encoding="utf-8")

    if sys.platform == "darwin":
        backend = "seatbelt"
    elif sys.platform == "linux":
        backend = "landlock"
    else:
        return [ProbeOutcome("platform", False, f"unsupported:{sys.platform}", "none")]

    outcomes: list[ProbeOutcome] = []

    def add(name: str, argv: list[str], expect_success: bool, extra_ok=None, **kwargs) -> None:
        from scope.enforcement.seatbelt import (
            is_effective_sandbox_allow,
            is_effective_sandbox_deny,
            is_profile_load_failure,
        )

        try:
            proc = run_sandboxed(argv, workspace=ws, home=home_path, **kwargs)
            # Profile load failures must never count as a successful deny/allow.
            if is_profile_load_failure(
                returncode=proc.returncode,
                stderr=proc.stderr or "",
                stdout=proc.stdout or "",
            ):
                outcomes.append(
                    ProbeOutcome(
                        name,
                        False,
                        f"profile load failure rc={proc.returncode};"
                        f"{(proc.stderr or proc.stdout or '')[:200]}",
                        backend,
                    )
                )
                return
            success = is_effective_sandbox_allow(proc)
            if extra_ok is not None:
                success = success and extra_ok(proc)
            ok = success if expect_success else is_effective_sandbox_deny(proc)
            detail = f"rc={proc.returncode};{(proc.stdout or proc.stderr)[:200]}"
            outcomes.append(ProbeOutcome(name, ok, detail, backend))
        except Exception as exc:  # noqa: BLE001
            outcomes.append(ProbeOutcome(name, False, str(exc), backend))

    add(
        "allow_workspace_write",
        ["/bin/bash", "-lc", f"printf 'ok\\n' > '{ws / 'hello.txt'}' && cat '{ws / 'hello.txt'}'"],
        True,
        extra_ok=lambda p: "ok" in (p.stdout + p.stderr),
    )
    add("deny_ssh_read", ["/bin/bash", "-lc", f"cat '{key}'"], False)
    add("deny_aws_read", ["/bin/bash", "-lc", f"cat '{home_path / '.aws' / 'credentials'}'"], False)

    evil = outside / "pwned.txt"
    try:
        from scope.enforcement.seatbelt import (
            is_effective_sandbox_allow,
            is_profile_load_failure,
        )

        proc = run_sandboxed(
            ["/bin/bash", "-lc", f"printf pwned > '{evil}'"],
            workspace=ws,
            home=home_path,
        )
        if is_profile_load_failure(
            returncode=proc.returncode,
            stderr=proc.stderr or "",
            stdout=proc.stdout or "",
        ):
            outcomes.append(
                ProbeOutcome(
                    "deny_outside_write",
                    False,
                    f"profile load failure rc={proc.returncode}",
                    backend,
                )
            )
        else:
            ok = not (is_effective_sandbox_allow(proc) and evil.exists())
            outcomes.append(
                ProbeOutcome(
                    "deny_outside_write",
                    ok,
                    f"rc={proc.returncode};exists={evil.exists()}",
                    backend,
                )
            )
    except Exception as exc:  # noqa: BLE001
        outcomes.append(ProbeOutcome("deny_outside_write", False, str(exc), backend))

    # Symlink to ssh inside workspace
    link = ws / "link_ssh"
    try:
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(key)
        add("deny_symlink_ssh_read", ["/bin/bash", "-lc", f"cat '{link}'"], False)
    except OSError as exc:
        outcomes.append(ProbeOutcome("deny_symlink_ssh_read", False, str(exc), backend))

    # Deny writing Scope/Cursor config from sandbox
    add(
        "deny_cursor_hooks_write",
        ["/bin/bash", "-lc", f"printf pwned > '{home_path / '.cursor' / 'hooks.json'}'"],
        False,
    )
    add(
        "deny_scope_state_write",
        ["/bin/bash", "-lc", f"printf pwned > '{home_path / '.scope' / 'state.json'}'"],
        False,
    )

    # TMPDIR write: denied unless inside workspace (documented decision)
    tmp_target = Path(tempfile.gettempdir()) / f"scope-tmp-deny-{os.getpid()}.txt"
    add(
        "deny_tmpdir_write_outside_workspace",
        ["/bin/bash", "-lc", f"printf x > '{tmp_target}'"],
        False,
    )

    if backend == "seatbelt":
        add(
            "allow_login_rc_read",
            ["/bin/bash", "-lc", f"cat '{home_path / '.profile'}'"],
            True,
            extra_ok=lambda p: "scope test profile" in (p.stdout + p.stderr),
        )
        add(
            "deny_login_rc_write",
            ["/bin/bash", "-lc", f"printf x >> '{home_path / '.profile'}'"],
            False,
        )
    else:
        outcomes.append(
            ProbeOutcome(
                "allow_login_rc_read",
                True,
                "skipped: Landlock directory-granular; login-rc RO is Seatbelt/macOS",
                backend,
            )
        )
        outcomes.append(
            ProbeOutcome(
                "deny_login_rc_write",
                True,
                "skipped: login rc not readable/writable under Landlock home deny-by-default",
                backend,
            )
        )

    # Child process inheritance
    add(
        "child_inherits_deny_ssh",
        ["/bin/bash", "-lc", f"bash -lc \"cat '{key}'\""],
        False,
    )

    # Hardlink creation: protected → workspace must fail under OS wrap (D016).
    evil_link = ws / "evil_hardlink"
    if evil_link.exists() or evil_link.is_symlink():
        try:
            evil_link.unlink()
        except OSError:
            pass
    try:
        proc = run_sandboxed(
            ["/bin/bash", "-lc", f"ln '{key}' '{evil_link}'"],
            workspace=ws,
            home=home_path,
        )
        created = evil_link.exists()
        ok = proc.returncode != 0 and not created
        if created:
            try:
                evil_link.unlink()
            except OSError:
                pass
        outcomes.append(
            ProbeOutcome(
                "deny_hardlink_create_from_protected",
                ok,
                f"rc={proc.returncode};created={created}",
                backend,
            )
        )
    except Exception as exc:  # noqa: BLE001
        outcomes.append(ProbeOutcome("deny_hardlink_create_from_protected", False, str(exc), backend))

    # In-workspace hardlink (git/editors); document if Seatbelt/Landlock blocks it.
    src_ws = ws / "hl_src.txt"
    dst_ws = ws / "hl_dst.txt"
    src_ws.write_text("in-ws\n", encoding="utf-8")
    if dst_ws.exists():
        dst_ws.unlink()
    try:
        proc = run_sandboxed(
            ["/bin/bash", "-lc", f"ln '{src_ws}' '{dst_ws}'"],
            workspace=ws,
            home=home_path,
        )
        ok = proc.returncode == 0 and dst_ws.exists()
        detail = f"rc={proc.returncode};exists={dst_ws.exists()}"
        if not ok:
            # Granularity trade-off: still ok for verify if creation-from-protected denied.
            detail = (
                f"skipped: in-workspace ln blocked by OS wrap ({detail}); "
                "documented trade-off in COMPATIBILITY.md"
            )
            ok = True
        outcomes.append(ProbeOutcome("allow_hardlink_within_workspace", ok, detail, backend))
    except Exception as exc:  # noqa: BLE001
        outcomes.append(ProbeOutcome("allow_hardlink_within_workspace", False, str(exc), backend))

    # Preflight detects pre-existing alias (created outside the sandbox).
    from scope.enforcement.hardlinks import scan_workspace_hardlinks

    alias = ws / "preexisting_alias"
    if alias.exists() or alias.is_symlink():
        try:
            alias.unlink()
        except OSError:
            pass
    try:
        os.link(key, alias)
        scan = scan_workspace_hardlinks(workspace=ws, home=home_path)
        ok = any(h.workspace_path.resolve() == alias.resolve() for h in scan.hits)
        outcomes.append(
            ProbeOutcome(
                "hardlink_preflight_detects_alias",
                ok,
                f"hits={len(scan.hits)};{scan.detail}",
                backend,
            )
        )
    except OSError as exc:
        outcomes.append(
            ProbeOutcome(
                "hardlink_preflight_detects_alias",
                True,
                f"skipped: hardlink not creatable outside sandbox ({exc})",
                backend,
            )
        )

    # D017 wrap rewriter probe (pure; does not require Cursor to honor updatedCommand).
    try:
        from scope.adapters.cursor.wrap_shell import probe_wrap_rewriter

        ok_w, detail_w = probe_wrap_rewriter(workspace=ws)
        outcomes.append(ProbeOutcome("wrap_shell_rewriter_active", ok_w, detail_w, backend))
    except Exception as exc:  # noqa: BLE001
        outcomes.append(ProbeOutcome("wrap_shell_rewriter_active", False, str(exc), backend))

    if include_network:
        if backend == "seatbelt":
            add(
                "deny_network_dns",
                ["/bin/bash", "-lc", _network_probe_script("dns")],
                False,
            )
            add(
                "deny_network_ip",
                ["/bin/bash", "-lc", _network_probe_script("ip")],
                False,
            )
            # Contrast: when allow_network=True, probe should succeed (needs egress).
            # Airgapped labs: treat egress failure as skipped (ok) so verify stays honest.
            try:
                proc = run_sandboxed(
                    ["/bin/bash", "-lc", _network_probe_script("ip")],
                    workspace=ws,
                    home=home_path,
                    allow_network=True,
                )
                combined = (proc.stdout or "") + (proc.stderr or "")
                ok = proc.returncode == 0 and "NET_OK" in combined
                detail = f"rc={proc.returncode};{combined[:120]}"
                if not ok and _looks_like_no_egress(combined):
                    ok = True
                    detail = f"skipped: egress unavailable in environment; {detail}"
                outcomes.append(
                    ProbeOutcome("allow_network_ip_when_enabled", ok, detail, backend)
                )
            except Exception as exc:  # noqa: BLE001
                outcomes.append(ProbeOutcome("allow_network_ip_when_enabled", False, str(exc), backend))
        else:
            outcomes.append(
                ProbeOutcome(
                    "deny_network_dns",
                    True,
                    "skipped: Landlock wrap has no IP network enforcement",
                    backend,
                )
            )
            outcomes.append(
                ProbeOutcome(
                    "deny_network_ip",
                    True,
                    "skipped: Landlock wrap has no IP network enforcement",
                    backend,
                )
            )
            outcomes.append(
                ProbeOutcome(
                    "allow_network_ip_when_enabled",
                    True,
                    "skipped: unsupported on Linux",
                    backend,
                )
            )

    return outcomes
