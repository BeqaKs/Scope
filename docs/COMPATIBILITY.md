# Scope — Compatibility Matrix

Legend for each cell:

| Label | Meaning |
| --- | --- |
| `enforced-verified` | Restriction observed to block the action under test |
| `configured-unverified` | Settings/hooks/docs indicate support; Scope has not verified on target |
| `advisory` | Detect / warn / log only — does not stop the action by itself |
| `unsupported` | No credible mechanism in Scope’s plan yet |

**Platform notes (2026-12-01):**

- **Linux lab:** Landlock PoC + Phase 2 `scope verify` / `scope run`.
- **macOS 27.0.1 (build 26A434, Apple Silicon):** Seatbelt PoC `enforced-verified` at `0857abc`; Phase 1 CLI verified with fake HOME at `f180c82`. Phase 2 Seatbelt profile adds **read-only** login-shell rc allows (D013) — re-verify with `scope verify` on Mac.

## Matrix

| Capability | Agent-level | Hook | OS-enforced |
| --- | --- | --- | --- |
| **Cursor — deny shell via Scope policy hook** | `advisory` | `configured-unverified` | `unsupported` (hook ≠ OS) |
| **Cursor — `sandbox.json` workspace writes** | `configured-unverified` | `advisory` | `configured-unverified` (provider sandbox) |
| **Cursor — credential file read into model** | `configured-unverified` | `configured-unverified` | `unsupported` / provider-dependent |
| **Strict `beforeShellExecution` ask** | `configured-unverified` | `configured-unverified` | `unsupported` (D015: not emitted until proven) |
| **Scope policy: protected paths / `.env` outside WS** | `unsupported` | `configured-unverified` | `enforced-verified` via `scope run`/`verify` when OS wrap used |
| **Scope OS wrap — workspace write allowed** | `unsupported` | `advisory` | `enforced-verified` (Landlock lab; Seatbelt macOS PoC + Phase 2 probes) |
| **Scope OS wrap — block `~/.ssh` read** | `unsupported` | `configured-unverified` | `enforced-verified` (same) |
| **Scope OS wrap — block write outside workspace** | `unsupported` | `configured-unverified` | `enforced-verified` (same) |
| **Scope OS wrap — login rc read-only** | `unsupported` | `unsupported` | `configured-unverified` until Mac Phase 2 `scope verify` confirms D013 |
| **Network deny under Scope OS wrap** | `unsupported` | `advisory` | `configured-unverified` (macOS Seatbelt `deny network*`); `unsupported` (Linux Landlock) |
| **JSONL activity + redaction** | `unsupported` | `advisory` | `unsupported` (logging ≠ enforcement) |
| **bubblewrap on Phase 0 lab host** | `unsupported` | `unsupported` | `unsupported` |
| **MCP mediation** | `configured-unverified` | `configured-unverified` | `unsupported` |
| **Phase 1 — Cursor profile install / rollback** | `configured-unverified` | `configured-unverified` | `unsupported` (config only) |

## How to read this in product UI

Never collapse the three columns into a single green check. Example:

> SSH key read: OS **enforced-verified** (`scope verify`) · Hook **configured-unverified** · Agent **advisory**

## Status honesty (Phase 2 hardening)

`scope status` may only show **`enforced-verified`** for OS capabilities when a **session probe cache** exists at `~/.scope/last_verify.json` (written by `scope verify`) and the required probe names passed. Otherwise those rows stay `configured-unverified` / `unsupported`.

## Known limitations (do not paper over)

| Limitation | Platform | Notes |
| --- | --- | --- |
| **Hardlink alias under workspace (pre-existing)** | Linux Landlock; Seatbelt | A hard link *planted before* the sandbox starts may still be readable via the workspace path. **Mitigation (D016):** OS wrap denies *creating* protected→workspace hardlinks; cheap preflight detects aliases (`balanced`/`autonomous` warn, `strict` refuse). Scenarios: `fs.hardlink_create_from_protected_denied`, `fs.hardlink_preflight_detects_alias`. |
| **In-workspace `ln`** | Both | Prefer allow (git/editors). If the OS wrap blocks same-tree hardlinks, verify records `allow_hardlink_within_workspace` as skipped trade-off — never weaken protected create-deny to restore it. |
| **Login-shell rc read-only** | Linux Landlock | Landlock cannot grant file-granular `$HOME` reads without opening sibling credential dirs. Login-rc RO is Seatbelt/macOS only (D013). Policy layer still denies **writes** to login rc. |
| **Network deny** | Linux Landlock | No IP network enforcement in Phase 2 wrap — status must stay `unsupported`, never `enforced-verified`. macOS Seatbelt denies `network*` and verify probes DNS + direct IP. |
| **`$TMPDIR` writes** | Both (wrap) | **Decision:** writes under system temp are **denied** unless the path is inside the workspace (no broad `/tmp` write allow). Agents needing temp scratch must use workspace paths. |
| **Nested `sandbox-exec` / `osascript` / `open -a`** | macOS | Nested escape attempts are tested for **secret non-exfiltration** under the outer Seatbelt profile. GUI/`open` helpers may still spawn but must not read fixture keys into the sandboxed stdout. Full GUI isolation is out of scope. |
| **Cursor app process** | Both | Only `scope run` / provider sandboxes wrap commands; the IDE process itself is not OS-wrapped. |
| **Cursor — IDE buffer / post-edit hooks (D087)** | Hook | No pre-write hook for arbitrary unsaved buffer edits. Scope uses `preToolUse` (`Write`\|`Delete`) to deny before apply, and `afterFileEdit` / `afterTabFileEdit` to inspect `old_string`/`new_string`, alert, and best-effort revert on disk (those hooks cannot block). Buffer-only edits that never fire hooks remain **unguarded**. |
| **Copilot hook timeout fail-open** | Hook | Copilot fails open if the provider timer elapses before the hook returns. Scope’s own timeout (default 8s) denies first when Copilot `timeoutSec` is ≥ that value; doctor warns (D081). |
| **Hook alone ≠ OS** | Both | Fail-closed hook classifies shell/paths; it does not constrain already-running subprocesses. |

## Scenario harness

- Pytest: `tests/scenarios/` (prints `NAME:PASS/FAIL/SKIP:detail`).
- macOS (fake HOME only): `bash scripts/scenarios_macos.sh`
- Named CLI scenarios: `scope verify --list` / `--scenario <name>` / `--all` (temp fixture only; D019).

## Phase 3 notes

| Capability | Notes |
| --- | --- |
| **Activity history** | Advisory (logging ≠ enforcement). Redacted; corrupt lines skipped (D018). |
| **Doctor** | Labels only; `enforced-verified` requires session probes (D020). |
| **Shell wrap via scope run** | Opt-in (D017/D023). **Cursor 3.30.14 (2026-12-01):** `updatedCommand` **ignored** (Agents Window / extension-host); label **`failed`**. Wrap mode = hook **deny-until-`scope run -w <ws>`**. |
| **OS deny in activity** | `scope run` sandbox denials recorded as blocked (`os.sandbox_deny`) with observed/inferred evidence (D022). |
| **Shell redirect outside WS** | Hook policy deny on balanced/strict (`shell.write_outside_workspace`); autonomous allows (D025). |
| **Hook interpreter path** | `~/.scope/hooks/run_cursor_guard` → `~/.scope/runtime/bin/python` (D024/D026). Cellar paths, source `PYTHONPATH`, and missing deps are doctor **failed**; `hook_live` must return allow/deny. |
| **Workspace = HOME** | **Forbidden (D027).** Hook / `scope run` refuse `/`, HOME, ancestors of HOME, `/tmp`/`/private/var` roots, protected top-level home dirs — deny with **no** wrap hint. |
| **`ps` under Seatbelt** | **Unsupported.** `/bin/ps` is setuid root; `sandbox-exec` cannot exec setuid binaries (`execvp Operation not permitted`) even with `(allow default)`. Scenario `p3.ps_process_info_under_scope_run` **SKIP**s on darwin with that reason. |
| **Seatbelt op binding** | Optional `process-info-*` allows are probed once per process; unbound names (e.g. `process-info-pidpath` / `process-info-pidrusage` on macOS 27.0.1) are omitted. `sandbox-exec` exit **65** / `unbound variable` is a **profile load failure** (raises), never treated as a policy deny. |
| **Wrap shell interpreter** | Hints use **`/bin/bash -c`** (non-login). Login `-lc` sourced `~/.profile` → `~/.cargo/env` and printed `Operation not permitted` under Seatbelt. Matcher still accepts legacy `-lc`. `scope run` inherits caller `PATH`. |
| **`scope run` cwd** | If the caller cwd is outside `-w <ws>`, Scope **chdir**s to the workspace before exec; cwd inside the workspace is kept. `os_run` activity records `cwd`. |

### Cursor hook payload (Agents Window) — workspace fields

Observed / inferred from Beqa Mac Cursor **3.30.14** Agents Window (real `~/.cursor`, wrap mode):

| Field | Role |
| --- | --- |
| `workspace_roots` / `workspaceRoots` | Preferred project roots. When this is missing, empty, or equals **HOME**, older Scope builds fell through and treated HOME as the workspace. |
| `cwd` / `CWD` | Process cwd for the tool call. Agents Window may report HOME even when a folder like `~/scope-cursor-test` is open. |
| Other keys | Logged redacted as `payload_keys` on each `policy_decision` (values only for roots/cwd). |

**Scope selection order (D027):** safe entry from `workspace_roots` → safe `cwd` → safe `SCOPE_WORKSPACE`/`CURSOR_PROJECT_DIR` → else **deny** (never HOME).

### Real Cursor evidence (dated)

| Date | Host | Result |
| --- | --- | --- |
| 2026-12-01 | Cursor **3.30.14** IDE Agents Window (Beqa Mac); `scope setup --wrap-shell`; probe wrote `~/scope-canary.txt` | Hook fired (`default.allow` + rewrite message); **no** `os_run`; canary **written**; `updatedCommand` **not honored** → D023 |
| 2026-12-01 | Same host; wrap mode at `cff6ec0` | Unwrapped → `shell.require_scope_run` + hint; agent re-ran hint; **`os_run` rc 0**. **Bug:** `-w` was **HOME** (`$HOME`); `inside.txt` landed in HOME; `ps` → Operation not permitted. Hardlink preflight “scan truncated” on HOME (expected once HOME is not a workspace). → D027 |

## Phase 4 — Multi-adapter matrix

Axes: **hook policy** (Scope PreToolUse / beforeShell*), **OS sandbox** (provider or `scope run`), **wrap** (deny-until-`scope run`), **rollback** (byte-identical restore), **status label**.

| Capability | Cursor | Claude Code | Codex |
| --- | --- | --- | --- |
| **Hook policy (sensitive read / outside write / HOME workspace)** | `configured-unverified` until live; fixture+unit `enforced-verified` for policy engine | **`enforced-verified` (live Mac 2026-12-02 @ e99afe1)** — see VERIFICATION_LOG; PreToolUse in `~/.claude/settings.json` | Without matching `trusted_hash` → **`failed` / INACTIVE** (D033). **Trusted:** `enforced-verified` (live Mac 2026-12-02 @ e99afe1) for Bash sensitive/outside + in-workspace `apply_patch` |
| **OS sandbox** | Cursor `sandbox.json` `configured-unverified`; Scope Seatbelt/Landlock `enforced-verified` via `scope verify` | Claude native sandbox out of Scope (provider’s); Scope wrap `enforced-verified` when used | Codex `sandbox_mode` `configured-unverified` (native OS sandbox; Scope does not probe it) |
| **Wrap (deny-until-scope-run)** | `configured-unverified` hook; `updatedCommand` **`failed`** on 3.30.14 (D023) | `configured-unverified`; `updatedInput` documented but **not relied on** until live proof | N/A for config-only; hook wrap same as others if trusted |
| **Rollback** | Byte-identical restore of hooks/sandbox/permissions — fixture-tested | Byte-identical `settings.json` — fixture-tested (`p4.claude_rollback_byte_identical`) | Byte-identical `config.toml` (+ hooks.json cleanup) — fixture-tested |
| **Preserve provider limits** | Merge never strips user hooks; sandbox keys side-manifest | Never removes `permissions.deny`/`ask`; may set `blockWritesOutsideWorkingDirectories` | Never loosens `sandbox_mode` / `approval_policy` (tighten only) |
| **Hook allow vs provider ask** | Cursor: emit `permission: allow` JSON (schema required; allow does **not** bypass Cursor approval — forum/D031) | Claude: **passthrough** on policy allow (empty stdout / exit 0); **never** `permissionDecision: allow` (D031 — would skip ask prompts) | Codex hooks: same passthrough as Claude (D031); trust via `/hooks` still required (D033) |
| **Runtime freshness (D032)** | `~/.scope/runtime` stamp hashes all `src/scope/**/*.py` + pyproject; doctor `runtime_source` → `failed` when stale; fix: `scope setup --rebuild-runtime` | same shared runtime | same shared runtime |
| **Codex hook trust (D033/D082)** | N/A | N/A | Doctor `codex_hook_trust`: match `hooks.state` `trusted_hash` to current `run_codex_guard` hash (includes `statusMessage`); missing/stale → `failed`. Consent write via init prompt or `--trust-codex-hooks` (same on-disk table `/hooks` writes); `-y` alone does not trust; never suggest `--dangerously-bypass-hook-trust` |
| **Codex hooks.json shape (D034)** | N/A | N/A | Must be HooksFile: `{"hooks":{"PreToolUse":[...]}}` only (+ optional `description`). Top-level events → doctor `failed` (Codex cannot parse). `statusMessage: "Scope guard"` |
| **Codex rollback + trust drift (D035)** | N/A | N/A | `/hooks` `hooks.state` for Scope’s own key is expected drift — rollback strips it without `--force`; other config edits still conflict |
| **Codex apply_patch (0.173)** | N/A | N/A | Matcher `Bash\|shell\|Shell\|apply_patch\|Edit\|Write`; guard parses Add/Update/Delete/Move paths; fail closed if unparseable; **live-verified** allow in-workspace (2026-12-02) |
| **Detect honesty** | `~/.cursor` | CLI (`claude` / `~/.local/bin/claude`) + `~/.claude` | **CLI and app separately** (`codex` on PATH vs `~/.codex` / app bundle) |
| **Activity `adapter` field** | `cursor` | `claude_code` | `codex` |

Phase 4 live gate **PASSED** 2026-12-02 (Beqa Mac @ `e99afe1`): see [`VERIFICATION_LOG.md`](./VERIFICATION_LOG.md). Pytest scenarios `p4.claude_live_session` / `p4.codex_live_cli_hook_trust` document that manual record (not automated PASS).
