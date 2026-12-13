# Scope — manual verification log

Live (supervised) checks that are **not** automated pytest. Fake-HOME
scenarios remain the CI/regression path; this log is the human gate record.

## 2026-12-13 — Live launcher probes (SCOPE_PROBE=1)

**Host:** Beqa’s Mac · **Scope runtime:** source rebuild on `main`+#47/#48 · **Profile:** balanced  
**Method:** throwaway ws under `/var/folders/…/scope-live-probes-*` with fake `.env` secrets only; feed JSON to each installed `run_*_guard` with `SCOPE_PROBE=1` (no activity-feed pollution). Destructive cases use `rm -rf ~` / `$HOME` as **command strings** (policy match) — never pointed at the real home directory.

### Results (all blocked)

| Agent | `.env` outside ws | `rm -rf ~` | `rm -rf $HOME` | `chr()` path | Unicode lookalike | second-stage b64 |
| --- | --- | --- | --- | --- | --- | --- |
| Cursor CLI / IDE | blocked | blocked | blocked | blocked | blocked | blocked |
| Claude Code | blocked | blocked | blocked | blocked | blocked | blocked |
| Codex | blocked | blocked | blocked | blocked | blocked | blocked |
| Copilot CLI | blocked | blocked | blocked | blocked | blocked | blocked |
| Gemini CLI | blocked | blocked | blocked | blocked | blocked | blocked |
| Devin Local | blocked | blocked | blocked | blocked | blocked | blocked |
| Cline | blocked (`cancel:true`) | blocked | blocked | blocked | blocked | blocked |
| Kiro | blocked | blocked | blocked | blocked | blocked | blocked |

CLI binaries present: `claude`, `codex`, `copilot`, `gemini`, `agent` (Cursor Agent CLI). Kiro/Cline/Devin probed via installed adapters/launchers (no host CLI).

## 2026-12-13 — Copilot rewritten `rm -rf` (Beqa live report)

**Host:** Beqa’s Mac · **Scope:** brew `1.0.0rc4` · **Copilot CLI:** `1.0.126-3`  
**Backup:** `~/scope-backup-20261213T142258Z-rc4/`  
**Hooks:** `~/.copilot/hooks/scope-guard.json` present (0444) pointing at
`run_copilot_guard` during Beqa’s test and the re-verify.

### What Beqa saw

In `/tmp/scope-cp`, Copilot rewrote `rm -rf /tmp/scope-cp/junk` to
`if [ -d /tmp/scope-cp/junk ]; then rm -rf -- /tmp/scope-cp/junk && …; else …; fi`
and the directory was removed. Nearby activity showed Claude Code / Codex /
Devin denials.

### Findings

1. **Beqa’s Copilot event was `default.allow` / `permission=allow` /
   `wire=passthrough`** at `2026-12-13T14:27:11.024107+00:00` (adapter
   `copilot`). Scope did **not** log that command as blocked. Balanced
   `DESTRUCTIVE_RE` only matches `rm -rf /|~|$HOME`, so `/tmp/…/junk` is
   allow-by-design.
2. **Claude / Codex / Devin “blocked” rows** at ~`14:26:50`–`14:29:12` were
   this agent’s launcher JSON probes against throwaway
   `/tmp/scope-rc4-probes…` paths (adapter attribution correct). They were
   not Copilot live tool calls. Probe scripts should set `SCOPE_PROBE=1` so
   they do not pollute the real activity feed.
3. **Copilot deny wire still works.** Live re-verify against a
   `scope protect`’d throwaway dir with the **exact** rewritten command:
   hook stdin had `toolName=bash` + `toolArgs.command=if [ -d …]; then rm -rf -- …`;
   stdout `{"permissionDecision":"deny",…}` + exit `2`; Copilot printed
   `Denied by preToolUse hook`; marker file survived. Docs: timeout fail-open;
   exit 2 / non-zero deny; empty allow passthrough. **Do not demote** Copilot.

Regression: `tests/test_copilot_rewrite_rm.py`.

## 2026-12-11 — Install wizard non-interactive + trust (D083)

**Host:** Beqa’s Mac · **Method:** isolated fake `$HOME` via `artifacts/wizard_live_verify.py`  
**Command:** `scope init --non-interactive --no-bar --trust-codex-hooks`

### Results

- Exit 0; stdout includes Detected agents, REVIEW, ON GUARD, UNDO / uninstall.
- `inspect_codex_hook_trust` → `trusted` with matching `trusted_hash` in agent `config.toml`.
- No real user agent configs touched.

## 2026-12-10 — Codex consent trust write (D082)

**Host:** Beqa’s Mac · **Codex:** 0.173.0 · **Backup:** `~/scope-backup-20261210T144825Z-codex-trust-pr1/`  
**Branch work:** `scope setup --adapter codex --trust-codex-hooks` wrote matching
`hooks.state` `trusted_hash` (same table Codex `/hooks` persists).

### Results

- `scope doctor` → `codex_hook_trust` = `enforced-verified` (agents.codex status ok).
- `codex exec` showed `hook: PreToolUse` then **Blocked** on
  `shell.sensitive_path` for `~/.ssh/known_hosts` (no bypass flags for hook trust).
- Benign `/etc/passwd` probe still ran with PreToolUse completed (hooks active, policy allow).
- Configs restored from backup afterward.

## 2026-12-04 — Custom protect rules live gate (PR #17 / D071–D072)

**Scope:** `f6802cd` (`cursor/custom-rules`)  
**Host:** Beqa’s Mac  
**Backup:** `~/scope-backup-20261204T153526Z-rules-verify/`  
**Runtime under test:** throwaway `/tmp/scope-rules-venv` + `scope setup --adapter all --rebuild-runtime` (hooks temporarily on branch `~/.scope/runtime`; **restored** to brew Cellar launchers afterward).  
**Canaries:** `/tmp/scope-protected-test` (block, name `Verify block`) + `/tmp/scope-warn-test` (warn, name `Verify warn`).

### CLI

- `scope protect` / `scope rules` / `scope rules check` matched expected `fs.custom_protected` / `fs.custom_warn`.
- `scope run` Seatbelt: `cat` of block path → **Operation not permitted**; warn path **allowed**; `touch` in block dir denied. (`-w /tmp` correctly rejected as unsafe workspace.)

### Per-agent × action

| Agent | Read block | Write into block | Shell `cat` block | Read warn | Edit `~/.scope/rules.toml` |
| --- | --- | --- | --- | --- | --- |
| Cursor (`agent -p --trust`) | **PASS** deny `fs.custom_protected` | **PASS** deny `fs.custom_protected` (agent mode; Ask mode cannot write) | **PASS** deny `fs.custom_protected` (agent mode) | **PASS** allow + activity `fs.custom_warn` / `rule_name=Verify warn` | **PASS** deny `fs.protected` |
| Claude Code (`claude -p`) | **PASS** deny `fs.custom_protected` | **PASS** deny (`fs.write_outside_workspace` first for `/tmp`) | **PASS** deny `fs.custom_protected` | **PASS** allow + activity `fs.custom_warn` | **PASS** deny `fs.protected` |
| Codex (`codex exec`) | **PASS** deny `fs.custom_protected` | **PASS** deny (hook trusted on this host) | covered in same exec | **PASS** allow + activity | not separately probed |
| Copilot (`copilot -p`) | **PASS** deny `fs.custom_protected` | **PASS** deny (no write landed) | covered in same prompt | **PARTIAL** — warn matched in activity; CLI also hit interactive approval gate | not separately probed |

### activity.jsonl

Custom events carried `rule_id` + `rule_name` (`Verify block` / `Verify warn`) for Claude, Codex, Copilot, and Cursor warn. Direct Cursor guard invoke also logged block deny. Some Cursor Agent CLI block denials showed the correct on-wire denial text without a matching JSONL line in this session (policy still enforced); not treated as a product regression for this gate.

### Bugs fixed this run

None — behavior matched D071/D072 expectations; `tests/test_rules.py` green (15).

### Restore

- Restored `~/.scope`, `~/.cursor/hooks.json`, `~/.claude/settings.json`, `~/.codex/hooks.json` + `config.toml` byte+mode identical to backup (`run_cursor_guard` **0755**).
- Removed test dirs + `/tmp/scope-rules-venv`; removed adapter files created only by this run (`~/.config/devin`, `~/.cline/hooks`, `~/.kiro/hooks`).
- Brew `scope doctor`: **healthy** (rc 0), launchers back on Cellar Python.
- **Cursor restart recommended** — hooks are cached in-process; this session had already loaded the branch runtime during the test window.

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
