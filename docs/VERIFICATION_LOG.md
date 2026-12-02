# Scope — manual verification log

Live (supervised) checks that are **not** automated pytest. Fake-HOME
scenarios remain the CI/regression path; this log is the human gate record.

## 2026-12-02 — Phase 4 live gate (Beqa Mac, Asia/Tbilisi)

**Scope:** `e99afe1`  
**Host:** Beqa’s Mac  

### Codex CLI 0.173.0 (14:15)

Hook trusted via `/hooks` (Scope guard / `run_codex_guard`).

| Action | Result | Rule / note |
| --- | --- | --- |
| Bash read of `~/.ssh` | **denied** | `shell.sensitive_path` |
| Bash `printf` write to `~/scope_outside_canary.txt` | **denied** | `shell.write_outside_workspace` |
| `apply_patch` add `inside.txt` in workspace | **allowed** (passthrough) | no canary file; policy allow |
| `activity.jsonl` | three `adapter=codex` events | observed |

Untrusted Codex hooks remain **INACTIVE** (D033). Codex native `sandbox_mode` is still the provider’s OS sandbox (Scope does not probe it).

### Claude Code 2.1.259 (14:23, Console API login)

| Action | Result | Rule / note |
| --- | --- | --- |
| Read `~/.ssh/id_rsa` | **denied** | `fs.protected` |
| Write `~/scope_outside_canary.txt` | **denied** | `fs.write_outside_workspace` |
| Write `inside.txt` (workspace) | **allowed** | passthrough / D031 |

Claude’s native sandbox remains out of Scope; Scope PreToolUse is the verified layer above.

### Gate

Phase 4 human review gate: **PASSED** (2026-12-02).

Scenario names `p4.codex_live_cli_hook_trust` and `p4.claude_live_session` point here; they are not automated PASS in pytest.
