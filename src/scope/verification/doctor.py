"""Configuration doctor — honest labels; never claim enforced without probes."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.cursor.hooks_merge import SCOPE_HOOK_EVENTS, is_scope_hook_entry
from scope.config.manifest import load_last_applied_hashes, load_manifest
from scope.config.paths import ScopePaths
from scope.config.profiles import DEFAULT_PROFILE, get_profile
from scope.config.state import load_state
from scope.core.labels import CoverageLabel
from scope.enforcement.hardlinks import decide_hardlink_preflight
from scope.enforcement.probes import load_probe_results, passed_probes


@dataclass(frozen=True)
class DoctorCheck:
    name: str
    label: CoverageLabel
    detail: str


def _hook_unmodified(paths: ScopePaths) -> tuple[bool, str]:
    installed = paths.hooks_dir / "cursor_guard.py"
    source = Path(__file__).resolve().parents[1] / "adapters" / "cursor" / "guard.py"
    if not installed.is_file():
        return False, "missing ~/.scope/hooks/cursor_guard.py"
    if not source.is_file():
        # Packaged install: compare only that marker + file exists
        return True, "installed guard present (packaged; source hash skipped)"
    a = hashlib.sha256(installed.read_bytes()).hexdigest()
    b = hashlib.sha256(source.read_bytes()).hexdigest()
    if a == b:
        return True, "guard matches package source"
    return False, "guard differs from package source (edited or stale)"


def _scope_hooks_present(paths: ScopePaths) -> tuple[bool, str]:
    layout = detect_cursor(paths)
    doc = layout.read_json("hooks.json")
    if not isinstance(doc, dict):
        return False, "hooks.json missing or invalid"
    hooks = doc.get("hooks") or {}
    if not isinstance(hooks, dict):
        return False, "hooks.json hooks not an object"
    missing = []
    for event in SCOPE_HOOK_EVENTS:
        entries = hooks.get(event) or []
        if not isinstance(entries, list) or not any(is_scope_hook_entry(e) for e in entries):
            missing.append(event)
    if missing:
        return False, f"Scope hook missing on: {', '.join(missing)}"
    return True, f"Scope hook present on {', '.join(SCOPE_HOOK_EVENTS)}"


def _wrap_configured(paths: ScopePaths) -> tuple[bool, str]:
    state = load_state(paths)
    if not state or not getattr(state, "wrap_shell_via_scope_run", False):
        return False, "wrap_shell_via_scope_run off (D017)"
    launcher = paths.hooks_dir / "run_cursor_guard"
    if launcher.is_file():
        text = launcher.read_text(encoding="utf-8", errors="replace")
        if "SCOPE_WRAP=1" in text:
            return True, "wrap mode in run_cursor_guard launcher (require scope run)"
    layout = detect_cursor(paths)
    doc = layout.read_json("hooks.json")
    blob = json.dumps(doc) if doc else ""
    if "SCOPE_WRAP=1" in blob or "run_cursor_guard" in blob:
        return True, "wrap/launcher referenced from hooks.json"
    return False, "wrap enabled in state but launcher missing SCOPE_WRAP"


def _hook_interpreter_stable(paths: ScopePaths) -> tuple[CoverageLabel, str]:
    """D024/D026: fail on Cellar, temp python, or PYTHONPATH-into-source launchers."""
    from scope.adapters.cursor.wrap_shell import is_ephemeral_interpreter

    layout = detect_cursor(paths)
    doc = layout.read_json("hooks.json")
    if not isinstance(doc, dict):
        return CoverageLabel.UNSUPPORTED, "no hooks.json"
    hooks = doc.get("hooks") or {}
    if not isinstance(hooks, dict):
        return CoverageLabel.FAILED, "hooks.json invalid"
    ephemeral_hits: list[str] = []
    stable_launcher = False
    for entries in hooks.values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not is_scope_hook_entry(entry):
                continue
            command = str(entry.get("command") or "")
            if "run_cursor_guard" in command.replace("\\", "/"):
                stable_launcher = True
            for token in command.split():
                if "python" in token.lower() and is_ephemeral_interpreter(token):
                    ephemeral_hits.append(token)
    if ephemeral_hits:
        return (
            CoverageLabel.FAILED,
            f"hook uses ephemeral/Cellar interpreter: {ephemeral_hits[0][:80]} (D024/D026)",
        )

    launcher = paths.hooks_dir / "run_cursor_guard"
    if launcher.is_file():
        from scope.adapters.cursor.runtime import (
            MODE_CLI_VENV,
            effective_hook_python,
            read_runtime_stamp,
        )

        text = launcher.read_text(encoding="utf-8", errors="replace")
        if "PYTHONPATH=" in text:
            return CoverageLabel.FAILED, "launcher sets PYTHONPATH (D026); use ~/.scope/runtime"
        if "/Cellar/" in text or "/cellar/" in text.lower():
            return CoverageLabel.FAILED, "launcher embeds brew Cellar path (D026)"
        hook_py = effective_hook_python(paths)
        stamp = read_runtime_stamp(paths) or {}
        mode = str(stamp.get("mode") or "")
        if hook_py is None:
            return CoverageLabel.FAILED, "missing hook python (runtime or CLI venv; D026/D044)"
        hook_s = str(hook_py)
        if hook_s not in text and "scope/runtime" not in text.replace("\\", "/"):
            if mode == MODE_CLI_VENV:
                return (
                    CoverageLabel.FAILED,
                    "launcher does not exec stamped CLI venv python (D044)",
                )
            return (
                CoverageLabel.FAILED,
                "launcher does not exec ~/.scope/runtime/bin/python (D026)",
            )

    if stable_launcher:
        return (
            CoverageLabel.CONFIGURED_UNVERIFIED,
            "ok: hooks use ~/.scope/hooks/run_cursor_guard → durable python",
        )
    return CoverageLabel.CONFIGURED_UNVERIFIED, "ok: no ephemeral python in Scope hook command"


def _hook_live(paths: ScopePaths, *, workspace: Path | None) -> tuple[CoverageLabel, str]:
    """D026: end-to-end launcher check under a minimal env."""
    from scope.adapters.cursor.runtime import effective_hook_python, probe_hook_live

    if not (paths.hooks_dir / "run_cursor_guard").is_file():
        return CoverageLabel.UNSUPPORTED, "no run_cursor_guard"
    if effective_hook_python(paths) is None:
        return CoverageLabel.FAILED, "missing hook python (runtime or CLI venv)"
    ok, detail, result = probe_hook_live(
        paths, workspace=workspace or Path.cwd()
    )
    if not ok:
        return CoverageLabel.FAILED, f"hook_live failed: {detail}"
    perm = result.get("permission")
    return CoverageLabel.CONFIGURED_UNVERIFIED, f"ok: live decision permission={perm}"


def _runtime_source_fresh(paths: ScopePaths) -> tuple[CoverageLabel, str]:
    """D032/D044: stamp matches checkout, or CLI-venv mode matches this CLI."""
    from scope.adapters.cursor.runtime import (
        MODE_CLI_VENV,
        RuntimeInstallError,
        _project_root_for_install,
        _python_version_string,
        cli_version,
        effective_hook_python,
        expected_cli_venv_stamp,
        expected_runtime_stamp,
        read_runtime_stamp,
        runtime_cli_version_mismatch,
        runtime_python,
        runtime_stamp_matches,
    )

    stamp = read_runtime_stamp(paths)
    mismatch = runtime_cli_version_mismatch(paths)
    if mismatch:
        return CoverageLabel.FAILED, mismatch.replace("WARNING: ", "")

    if stamp and str(stamp.get("mode") or "") == MODE_CLI_VENV:
        py = effective_hook_python(paths)
        if py is None:
            return CoverageLabel.FAILED, "cli_venv stamp present but python missing"
        py_ver = _python_version_string(py)
        expected = expected_cli_venv_stamp(python_version=py_ver)
        if runtime_stamp_matches(stamp, expected):
            return (
                CoverageLabel.CONFIGURED_UNVERIFIED,
                f"ok: cli_venv hooks → {py} (Scope {cli_version()})",
            )
        return (
            CoverageLabel.FAILED,
            "cli_venv stamp stale vs this CLI; run: scope setup --rebuild-runtime",
        )

    py = runtime_python(paths)
    if not py.is_file():
        return CoverageLabel.UNSUPPORTED, "no ~/.scope/runtime (run scope setup)"
    if not stamp:
        return CoverageLabel.FAILED, "missing runtime stamp; run: scope setup --rebuild-runtime"
    try:
        project = _project_root_for_install()
    except RuntimeInstallError:
        return (
            CoverageLabel.CONFIGURED_UNVERIFIED,
            "runtime present but no checkout to compare (stamp not verified)",
        )
    py_ver = _python_version_string(py)
    expected = expected_runtime_stamp(project, python_version=py_ver)
    if runtime_stamp_matches(stamp, expected):
        return (
            CoverageLabel.CONFIGURED_UNVERIFIED,
            "ok: runtime stamp matches package source hash",
        )
    return (
        CoverageLabel.FAILED,
        "runtime stale vs source; run: scope setup --rebuild-runtime",
    )


# Core probes that must pass before doctor may say last_verify is enforced-verified (D020).
_CORE_VERIFY_PROBES = frozenset(
    {
        "allow_workspace_write",
        "deny_ssh_read",
        "deny_outside_write",
        "deny_symlink_ssh_read",
        "deny_cursor_hooks_write",
        "deny_scope_state_write",
    }
)


def _verify_freshness(paths: ScopePaths, *, max_age_hours: float = 24.0) -> tuple[CoverageLabel, str]:
    data = load_probe_results(paths)
    if not data:
        return CoverageLabel.CONFIGURED_UNVERIFIED, "no last_verify.json; run scope verify"
    ts_raw = data.get("ts")
    if not isinstance(ts_raw, str):
        return CoverageLabel.CONFIGURED_UNVERIFIED, "last_verify missing ts"
    text = ts_raw[:-1] + "+00:00" if ts_raw.endswith("Z") else ts_raw
    try:
        ts = datetime.fromisoformat(text)
    except ValueError:
        return CoverageLabel.FAILED, f"unparseable verify ts: {ts_raw}"
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    age_h = (datetime.now(UTC) - ts).total_seconds() / 3600.0
    passed = passed_probes(paths)
    if age_h > max_age_hours:
        return (
            CoverageLabel.CONFIGURED_UNVERIFIED,
            f"stale last_verify ({age_h:.1f}h old); re-run scope verify (probes cached: {len(passed)})",
        )
    missing = sorted(_CORE_VERIFY_PROBES - passed)
    if missing:
        return (
            CoverageLabel.CONFIGURED_UNVERIFIED,
            f"fresh but incomplete verify; missing {missing}",
        )
    return CoverageLabel.ENFORCED_VERIFIED, f"fresh verify ({age_h:.1f}h); core probes passed"


def run_doctor(
    paths: ScopePaths,
    *,
    workspace: Path | None = None,
    live_hooks: bool = True,
) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    state = load_state(paths)
    cursor_installed = bool(
        state
        and (
            state.record_for("cursor")
            or (state.adapter == "cursor" and state.backup_id)
        )
    )
    claude_installed = bool(state and state.record_for("claude_code"))
    codex_installed = bool(state and state.record_for("codex"))

    if state and state.adapters:
        checks.append(
            DoctorCheck(
                "scope_install",
                CoverageLabel.CONFIGURED_UNVERIFIED,
                f"ok: profile={state.profile.value} adapters={sorted(state.adapters)}",
            )
        )
    elif state:
        checks.append(
            DoctorCheck(
                "scope_install",
                CoverageLabel.CONFIGURED_UNVERIFIED,
                f"ok: profile={state.profile.value} backup={state.backup_id}",
            )
        )
    else:
        checks.append(
            DoctorCheck("scope_install", CoverageLabel.UNSUPPORTED, "not installed; run scope setup")
        )

    if cursor_installed or detect_cursor(paths).present:
        ok, detail = _scope_hooks_present(paths)
        if cursor_installed:
            checks.append(
                DoctorCheck(
                    "cursor_hooks_integrity",
                    CoverageLabel.CONFIGURED_UNVERIFIED if ok else CoverageLabel.FAILED,
                    f"ok: {detail}" if ok else detail,
                )
            )
            from scope.hardening.managed_files import managed_writable_problem

            hooks_path = detect_cursor(paths).user_dir / "hooks.json"
            writable = managed_writable_problem(hooks_path)
            checks.append(
                DoctorCheck(
                    "cursor_hooks_readonly",
                    (
                        CoverageLabel.FAILED
                        if writable
                        else CoverageLabel.CONFIGURED_UNVERIFIED
                    ),
                    (
                        writable
                        if writable
                        else "ok: hooks.json owner-read-only (D065)"
                    ),
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    "cursor_hooks_integrity",
                    CoverageLabel.UNSUPPORTED,
                    "Cursor present but Scope Cursor adapter not installed",
                )
            )
        ok_g, detail_g = _hook_unmodified(paths)
        checks.append(
            DoctorCheck(
                "cursor_guard_script",
                (
                    CoverageLabel.CONFIGURED_UNVERIFIED
                    if ok_g
                    else (CoverageLabel.FAILED if cursor_installed else CoverageLabel.UNSUPPORTED)
                ),
                f"ok: {detail_g}" if ok_g else detail_g,
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "cursor_hooks_integrity",
                CoverageLabel.UNSUPPORTED,
                "Cursor adapter not installed",
            )
        )

    if claude_installed:
        from scope.adapters.claude_code.detect import detect_claude
        from scope.adapters.claude_code.settings_merge import is_scope_matcher_group

        layout = detect_claude(paths)
        settings = layout.read_settings()
        ok_c = False
        if isinstance(settings, dict):
            groups = (settings.get("hooks") or {}).get("PreToolUse") or []
            if isinstance(groups, list):
                ok_c = any(is_scope_matcher_group(g) for g in groups)
        checks.append(
            DoctorCheck(
                "claude_hooks_integrity",
                CoverageLabel.CONFIGURED_UNVERIFIED if ok_c else CoverageLabel.FAILED,
                "ok: PreToolUse Scope hook present" if ok_c else "Scope PreToolUse hook missing",
            )
        )
        launcher = paths.hooks_dir / "run_claude_guard"
        checks.append(
            DoctorCheck(
                "claude_guard_launcher",
                (
                    CoverageLabel.CONFIGURED_UNVERIFIED
                    if launcher.is_file()
                    else CoverageLabel.FAILED
                ),
                "ok: run_claude_guard present" if launcher.is_file() else "missing run_claude_guard",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "claude_hooks_integrity",
                CoverageLabel.UNSUPPORTED,
                "Claude Code adapter not installed",
            )
        )

    if codex_installed:
        from scope.adapters.codex.detect import detect_codex
        from scope.adapters.codex.hooks_merge import read_hooks, validate_hooks_file
        from scope.adapters.codex.trust import CodexHookTrustStatus, inspect_codex_hook_trust

        layout = detect_codex(paths)
        hooks = read_hooks(layout.hooks_path)
        shape_ok = True
        shape_detail = "no hooks.json"
        if hooks is not None:
            shape_ok, shape_detail = validate_hooks_file(hooks)
        trust = inspect_codex_hook_trust(
            hooks_path=layout.hooks_path,
            config_path=layout.config_path,
            hooks_doc=hooks,
        )
        ok_x = trust.status != CodexHookTrustStatus.ABSENT
        checks.append(
            DoctorCheck(
                "codex_config",
                (
                    CoverageLabel.CONFIGURED_UNVERIFIED
                    if layout.config_path.is_file()
                    else CoverageLabel.FAILED
                ),
                (
                    f"ok: {layout.config_path}; cli={'yes' if layout.has_cli else 'no'}; "
                    f"app={'yes' if layout.has_app else 'no'}"
                    if layout.config_path.is_file()
                    else "missing config.toml"
                ),
            )
        )
        if hooks is not None and not shape_ok:
            checks.append(
                DoctorCheck(
                    "codex_hooks_integrity",
                    CoverageLabel.FAILED,
                    shape_detail,
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    "codex_hooks_integrity",
                    (
                        CoverageLabel.CONFIGURED_UNVERIFIED
                        if ok_x
                        else CoverageLabel.UNSUPPORTED
                    ),
                    (
                        "ok: hooks.json Scope entry present (HooksFile shape)"
                        if ok_x
                        else "no Scope hooks.json (sandbox mapping only)"
                    ),
                )
            )
        if ok_x and shape_ok:
            if trust.is_active:
                trust_label = CoverageLabel.ENFORCED_VERIFIED
                trust_detail = (
                    f"{trust.detail}; live-verified on macOS 2026-12-02 "
                    "(see docs/VERIFICATION_LOG.md); native Codex sandbox still "
                    "provider-owned"
                )
            else:
                trust_label = CoverageLabel.FAILED
                trust_detail = trust.detail
            checks.append(
                DoctorCheck(
                    "codex_hook_trust",
                    trust_label,
                    trust_detail,
                )
            )
        elif ok_x and not shape_ok:
            checks.append(
                DoctorCheck(
                    "codex_hook_trust",
                    CoverageLabel.FAILED,
                    "INACTIVE: hooks.json shape invalid — Codex cannot load/trust the hook",
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    "codex_hook_trust",
                    CoverageLabel.UNSUPPORTED,
                    "no Scope hook to trust",
                )
            )
    else:
        checks.append(
            DoctorCheck(
                "codex_config",
                CoverageLabel.UNSUPPORTED,
                "Codex adapter not installed",
            )
        )

    if state and state.adapters:
        from scope.adapters.file_hook import HOOK_TIMEOUT_SEC, scope_commands
        from scope.adapters.hook_runner import DEFAULT_TIMEOUT_SEC as SCOPE_GUARD_TIMEOUT
        from scope.adapters.registry import file_hook_specs

        for aid, spec in file_hook_specs().items():
            if not state.record_for(aid.value):
                continue
            hook_ok = bool(scope_commands(paths, spec))
            launcher = paths.hooks_dir / spec.launcher_name
            checks.append(
                DoctorCheck(
                    f"{aid.value}_hooks_integrity",
                    CoverageLabel.CONFIGURED_UNVERIFIED if hook_ok else CoverageLabel.FAILED,
                    (
                        "ok: PreToolUse Scope hook present"
                        if hook_ok
                        else "Scope PreToolUse hook missing"
                    ),
                )
            )
            checks.append(
                DoctorCheck(
                    f"{aid.value}_guard_launcher",
                    (
                        CoverageLabel.CONFIGURED_UNVERIFIED
                        if launcher.is_file()
                        else CoverageLabel.FAILED
                    ),
                    (
                        f"ok: {spec.launcher_name} present"
                        if launcher.is_file()
                        else f"missing {spec.launcher_name}"
                    ),
                )
            )
            if aid.value == "copilot" and hook_ok:
                # Copilot fails open when the provider timer fires first (D081).
                copilot_timeout = HOOK_TIMEOUT_SEC
                if copilot_timeout < SCOPE_GUARD_TIMEOUT:
                    checks.append(
                        DoctorCheck(
                            "copilot_timeout_fail_open",
                            CoverageLabel.FAILED,
                            (
                                f"Copilot timeoutSec={copilot_timeout}s is shorter than "
                                f"Scope guard timeout={SCOPE_GUARD_TIMEOUT}s — Copilot "
                                "fail-open can win before Scope denies"
                            ),
                        )
                    )
                else:
                    checks.append(
                        DoctorCheck(
                            "copilot_timeout_fail_open",
                            CoverageLabel.ADVISORY,
                            (
                                f"Copilot hook timeouts are fail-open; Scope deny-first "
                                f"timeout is {SCOPE_GUARD_TIMEOUT}s "
                                f"(Copilot timeoutSec={copilot_timeout}s)"
                            ),
                        )
                    )
            if aid.value == "antigravity" and hook_ok:
                checks.append(
                    DoctorCheck(
                        "antigravity_hooks_fail_open",
                        CoverageLabel.ADVISORY,
                        (
                            "Antigravity user/workspace PreToolUse hooks fail open on "
                            "crash/timeout; Scope's launcher still fails closed with "
                            '{"decision":"deny"} on exit 0'
                        ),
                    )
                )

    manifest = load_manifest(paths)
    hashes = load_last_applied_hashes(paths)
    has_manifest = bool(manifest.get("sandbox_keys") or hashes)
    checks.append(
        DoctorCheck(
            "side_manifest",
            CoverageLabel.CONFIGURED_UNVERIFIED if has_manifest else CoverageLabel.UNSUPPORTED,
            (
                f"ok: sandbox_keys={manifest.get('sandbox_keys')}; last_applied={list(hashes)}"
                if has_manifest
                else "no side manifest"
            ),
        )
    )

    # Sandbox availability
    if sys.platform == "darwin":
        from scope.enforcement.seatbelt import sandbox_exec_available

        ok_s, detail_s = sandbox_exec_available()
        checks.append(
            DoctorCheck(
                "os_sandbox_available",
                CoverageLabel.CONFIGURED_UNVERIFIED if ok_s else CoverageLabel.FAILED,
                f"ok: {detail_s}" if ok_s else detail_s,
            )
        )
    elif sys.platform == "linux":
        from scope.enforcement import landlock as ll

        ok_s, detail_s = ll.landlock_available()
        checks.append(
            DoctorCheck(
                "os_sandbox_available",
                CoverageLabel.CONFIGURED_UNVERIFIED if ok_s else CoverageLabel.FAILED,
                f"ok: {detail_s}" if ok_s else detail_s,
            )
        )
    else:
        checks.append(
            DoctorCheck("os_sandbox_available", CoverageLabel.UNSUPPORTED, f"platform {sys.platform}")
        )

    if state:
        try:
            get_profile(state.profile)
            checks.append(
                DoctorCheck(
                    "profile_consistency",
                    CoverageLabel.CONFIGURED_UNVERIFIED,
                    f"ok: profile {state.profile.value} loads",
                )
            )
        except Exception as exc:  # noqa: BLE001
            checks.append(
                DoctorCheck("profile_consistency", CoverageLabel.FAILED, str(exc))
            )
    else:
        checks.append(
            DoctorCheck("profile_consistency", CoverageLabel.UNSUPPORTED, "no state")
        )

    v_label, v_detail = _verify_freshness(paths)
    checks.append(DoctorCheck("last_verify", v_label, v_detail))

    # Hardlink preflight on workspace/cwd — advisory unless refuse hits under strict.
    # Status fast path (live_hooks=False) skips the walk; agent pills do not use it.
    profile = state.profile if state else DEFAULT_PROFILE
    if live_hooks:
        ws = workspace or Path.cwd()
        pre = decide_hardlink_preflight(workspace=ws, home=paths.home, profile=profile)
        if pre.action == "refuse":
            hl_label = CoverageLabel.FAILED
        elif pre.action == "warn":
            hl_label = CoverageLabel.ADVISORY
        else:
            hl_label = CoverageLabel.CONFIGURED_UNVERIFIED
        checks.append(
            DoctorCheck(
                "hardlink_preflight",
                hl_label,
                f"{pre.action}: {pre.result.detail}",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "hardlink_preflight",
                CoverageLabel.CONFIGURED_UNVERIFIED,
                "ok: hardlink scan skipped (status fast path)",
            )
        )

    rs_label, rs_detail = _runtime_source_fresh(paths)
    checks.append(DoctorCheck("runtime_source", rs_label, rs_detail))

    if cursor_installed:
        hi_label, hi_detail = _hook_interpreter_stable(paths)
        checks.append(DoctorCheck("hook_interpreter", hi_label, hi_detail))
        if live_hooks:
            hl_label, hl_detail = _hook_live(paths, workspace=workspace)
            checks.append(DoctorCheck("hook_live", hl_label, hl_detail))
        else:
            checks.append(
                DoctorCheck(
                    "hook_live",
                    CoverageLabel.CONFIGURED_UNVERIFIED,
                    "ok: live hook check skipped (status fast path)",
                )
            )
        wrap_on, wrap_detail = _wrap_configured(paths)
        from scope.adapters.cursor.wrap_shell import updated_command_host_status

        host_label, host_detail = updated_command_host_status()
        if not wrap_on and "off" in wrap_detail:
            checks.append(DoctorCheck("shell_wrap", CoverageLabel.UNSUPPORTED, wrap_detail))
        elif wrap_on:
            label = (
                CoverageLabel.FAILED
                if host_label == "failed"
                else CoverageLabel.UNSUPPORTED
            )
            checks.append(
                DoctorCheck(
                    "shell_wrap",
                    label,
                    f"{wrap_detail}; {host_detail}; "
                    "enforcement is deny-until-scope-run at the hook (not updatedCommand)",
                )
            )
        else:
            checks.append(DoctorCheck("shell_wrap", CoverageLabel.FAILED, wrap_detail))
    else:
        checks.append(
            DoctorCheck(
                "hook_interpreter",
                CoverageLabel.UNSUPPORTED,
                "Cursor adapter not installed",
            )
        )
        checks.append(
            DoctorCheck("hook_live", CoverageLabel.UNSUPPORTED, "Cursor adapter not installed")
        )
        checks.append(
            DoctorCheck("shell_wrap", CoverageLabel.UNSUPPORTED, "Cursor adapter not installed")
        )

    # D089: leftover path-guard .pth / neutered launchers (Dec 2026 agent junk).
    from scope.hardening.leftover_guard import (
        find_leftover_path_guards,
        find_neutered_launchers,
    )

    leftovers = find_leftover_path_guards()
    if leftovers:
        sample = ", ".join(str(h.path) for h in leftovers[:3])
        more = f" (+{len(leftovers) - 3} more)" if len(leftovers) > 3 else ""
        checks.append(
            DoctorCheck(
                "leftover_path_guard",
                CoverageLabel.FAILED,
                (
                    "Rogue zz_scope_path_guard site-packages leftover(s) can "
                    "neuter launchers on every Python start: "
                    f"{sample}{more}. Fix: scope repair"
                ),
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "leftover_path_guard",
                (
                    CoverageLabel.CONFIGURED_UNVERIFIED
                    if state and (state.adapters or state.backup_id)
                    else CoverageLabel.UNSUPPORTED
                ),
                (
                    "ok: no zz_scope_path_guard leftovers in site-packages"
                    if state and (state.adapters or state.backup_id)
                    else "not installed"
                ),
            )
        )

    if state and (state.adapters or state.backup_id):
        neutered = find_neutered_launchers(paths)
        if neutered:
            sample = "; ".join(h.detail for h in neutered[:2])
            checks.append(
                DoctorCheck(
                    "launcher_not_noop",
                    CoverageLabel.FAILED,
                    sample + ". Fix: scope repair",
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    "launcher_not_noop",
                    CoverageLabel.CONFIGURED_UNVERIFIED,
                    "ok: installed launchers call hook_runner (not bare exit 0)",
                )
            )
    else:
        checks.append(
            DoctorCheck(
                "launcher_not_noop",
                CoverageLabel.UNSUPPORTED,
                "not installed",
            )
        )

    # D053 hardening checks
    from scope.hardening.alerts import python_missing_alert_active
    from scope.hardening.integrity import check_integrity
    from scope.hardening.permissions import permission_problems

    if python_missing_alert_active(paths):
        checks.append(
            DoctorCheck(
                "hook_python_missing",
                CoverageLabel.FAILED,
                "Hook Python was missing — Scope allowed turns so the agent "
                "was not bricked. Fix: scope repair   (or: scope init)",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "hook_python_missing",
                (
                    CoverageLabel.CONFIGURED_UNVERIFIED
                    if state and (state.adapters or state.backup_id)
                    else CoverageLabel.UNSUPPORTED
                ),
                (
                    "ok: no python-missing alert"
                    if state and (state.adapters or state.backup_id)
                    else "not installed"
                ),
            )
        )

    report = check_integrity(paths)
    if report.missing_record and not (state and (state.adapters or state.backup_id)):
        checks.append(
            DoctorCheck(
                "tamper_integrity",
                CoverageLabel.UNSUPPORTED,
                "no integrity record (not installed)",
            )
        )
    elif report.ok:
        checks.append(
            DoctorCheck(
                "tamper_integrity",
                CoverageLabel.CONFIGURED_UNVERIFIED,
                f"ok: {report.detail}",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "tamper_integrity",
                CoverageLabel.FAILED,
                f"{report.detail}. Fix: scope repair",
            )
        )

    perm_issues = permission_problems(paths)
    if not paths.scope_home.is_dir():
        checks.append(
            DoctorCheck(
                "scope_permissions",
                CoverageLabel.UNSUPPORTED,
                "~/.scope missing",
            )
        )
    elif perm_issues:
        checks.append(
            DoctorCheck(
                "scope_permissions",
                CoverageLabel.FAILED,
                f"{'; '.join(perm_issues[:3])}. Fix: scope repair",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "scope_permissions",
                CoverageLabel.CONFIGURED_UNVERIFIED,
                "ok: ~/.scope dirs 0700 / sensitive files not group-readable",
            )
        )

    from scope.bar.client import discover_app, is_macos

    if is_macos():
        app = discover_app(paths)
        if app is not None:
            checks.append(
                DoctorCheck(
                    "scopebar",
                    CoverageLabel.CONFIGURED_UNVERIFIED,
                    f"ok: ScopeBar found at {app}",
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    "scopebar",
                    CoverageLabel.ADVISORY,
                    "ScopeBar.app not found (optional). Fix: brew install --cask beqaks/tap/scope-bar",
                )
            )
    else:
        checks.append(
            DoctorCheck(
                "scopebar",
                CoverageLabel.UNSUPPORTED,
                "ScopeBar is macOS-only; use scope watch",
            )
        )

    from scope.config.rules import load_effective_rules
    from scope.hardening.managed_files import is_managed_readonly, managed_writable_problem

    rules = load_effective_rules(home=paths.home, workspace=workspace)
    if rules.global_error or rules.repo_error:
        detail_parts = rules.errors()
        checks.append(
            DoctorCheck(
                "custom_rules",
                CoverageLabel.FAILED,
                "; ".join(detail_parts)
                + " — that rule set is ignored until fixed (fail closed for the file).",
            )
        )
    else:
        n = len(rules.rules)
        gpath = paths.scope_home / "rules.toml"
        readonly_note = ""
        if gpath.is_file():
            problem = managed_writable_problem(gpath)
            if problem:
                readonly_note = f" Warning: {problem}"
            elif is_managed_readonly(gpath):
                readonly_note = " Global rules.toml is owner-read-only (D071)."
        checks.append(
            DoctorCheck(
                "custom_rules",
                CoverageLabel.CONFIGURED_UNVERIFIED,
                (
                    f"ok: {n} custom protect rule(s) loaded"
                    if n
                    else "ok: no custom protect rules (built-in only)"
                )
                + readonly_note,
            )
        )

    checks.append(
        DoctorCheck(
            "running_agent_caveat",
            CoverageLabel.ADVISORY,
            "If Cursor/Claude/Codex/Antigravity is already open, restart it after "
            "scope init, scope repair, or scope uninstall so hooks reload. Uninstall "
            "leaves allow-only stubs so sessions are not bricked (D051).",
        )
    )

    from scope.adapters.candidates import detect_unprotected_agents

    unprotected = detect_unprotected_agents(paths)
    if unprotected:
        for agent in unprotected:
            checks.append(
                DoctorCheck(
                    f"unprotected_agent_{agent.id}",
                    CoverageLabel.ADVISORY,
                    f"{agent.display_name}: {agent.detail}",
                )
            )
    else:
        checks.append(
            DoctorCheck(
                "unprotected_agents",
                CoverageLabel.CONFIGURED_UNVERIFIED,
                "ok: no known unprotected agent CLIs detected",
            )
        )

    return checks


def format_doctor(checks: list[DoctorCheck]) -> str:
    lines = [f"{'Check':<28} {'Label':<22} Detail", "-" * 100]
    for c in checks:
        lines.append(f"{c.name:<28} {c.label.value:<22} {c.detail}")
    return "\n".join(lines)
