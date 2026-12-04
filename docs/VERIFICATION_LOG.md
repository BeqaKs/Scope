# Scope — manual verification log

Live (supervised) checks that are **not** automated pytest. Fake-HOME
scenarios remain the CI/regression path; this log is the human gate record.

## 2026-12-04 — Live Mac verification + D065 (Beqa Mac)

**Scope:** `324a80f` (post D063/D064/D065)  
**Host:** Beqa’s Mac  
**Backup:** `~/scope-backup-20261204T101728Z-liveverify/`

### Install / doctor

- Local tap refresh + `brew reinstall beqaks/tap/scope-guard` (typer 0.28.0 after D064).
- `scope init` / `scope doctor`: all checks ok except **Codex hook trust** (manual `/hooks`).
- Managed hook modes after setup/repair: Cursor/Codex/Copilot **0444** (D065).

### Per-agent

| Agent | Result | Notes |
| --- | --- | --- |
| Cursor | **PASS** | Idempotent setup; Agent CLI (`agent -p --trust --mode ask`) allow; launcher deny on protected/sensitive; activity.jsonl |
| Claude Code | **PASS** | CLI allow in-workspace; deny protected read/write; obfuscated `chr(46)+"cursor"` write denied by OS 0444 after D065 |
| Codex | setup+launcher **PASS**; trust **INACTIVE** | Needs user `/hooks` trust; never auto-trust (D033) |
| Gemini CLI | setup+launcher **PASS**; live CLI **blocked** | `IneligibleTierError` / Antigravity migration on individual account |
| GitHub Copilot | **PASS** | `copilot -p` allow (PONG); launcher deny; hook file 0444 |
| Devin Local / Cline / Kiro / Windsurf | **N/A** | Not installed on this host |

### Failure policies

| Case | Result |
| --- | --- |
| Tamper Cursor hooks + `scope doctor` | failed (`cursor_hooks_integrity`, `cursor_hooks_readonly`, `tamper_integrity`) |
| `scope repair` | restores Scope hook + **0444** |
| Missing hook Python | allow fallback + `hook_python_missing` doctor alert |

### Promotion (D066)

Status `ENFORCED_VERIFIED` for Copilot PreToolUse when hook present; AGENTS_SUPPORT marks Cursor / Claude / Copilot live-verified. Gemini / uninstalled E1 agents remain configured-unverified.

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
