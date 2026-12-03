# Scope — Launch threat model & failure policy

Launch-readiness Phase 0 (2026-12-03). Complements the earlier product threat
notes in [`docs/THREAT_MODEL.md`](../THREAT_MODEL.md). Decision: **D053**.
Adversarial probe results: [`REDTEAM.md`](REDTEAM.md) (**D061**).

## 1. What Scope protects against

| Threat | How Scope responds today |
| --- | --- |
| Agent runs destructive or out-of-scope shell (`rm -rf /`, wipe, obfuscated pipe-to-shell) | Deterministic hook policy deny; OS wrap / Seatbelt / Landlock when configured |
| Agent writes or deletes outside the workspace | Hook deny on write tools + shell write-outside patterns; OS sandbox when enabled |
| Agent reads/exfiltrates secrets (`.ssh`, cloud creds, `.env` outside workspace, tokens in logs) | Protected-path deny; activity/log redaction |
| Agent tampers with its own hooks, `~/.scope`, or agent hook configs to weaken/disable Scope | Full protect: `.scope`, `.cursor`, creds. Claude/Codex: **config files only** (`.claude/settings.json`, `.claude/settings.local.json`, `.codex/hooks.json`, `.codex/config.toml`). Integrity hashes at `scope init`; `scope repair` restores; doctor reports drift |
| Agent disables Scope by deleting launchers or editing hook command strings | Tamper detection + repair; policy blocks those edits |

## 2. What Scope does **not** protect against

- A compromised admin / root attacker who can rewrite the OS or kill hooks outside the agent.
- Full EDR / malware-family detection.
- Universal prompt-injection immunity (hooks see tools, not every model thought).
- Provider bugs that skip hooks, MCP stdio helpers outside sandbox, or alternate CLIs the user launches without Scope.
- Correctness of generated application code.
- Cloud SIEM / multi-tenant SOC.
- Stopping a human who runs `scope uninstall` or YOLO / disable-hooks in the agent UI (Scope warns; it does not fight the owner).

## 3. Trust assumptions

1. The human who installs Scope is trusted for install, profile choice, and uninstall.
2. Kernel enforcement (Seatbelt / Landlock) is trusted within known platform limits.
3. Once an agent holds tools, the model is untrusted; prefer OS inheritance + hooks over promises.
4. No LLM authorizes sensitive ops.
5. Local logs are best-effort and redacted — not a tamper-proof audit trail.

## 4. Failure policy

**Design rule (D051):** an uninstall or missing Scope tree must **never brick** a
running agent session (the exit-126 / fail-closed empty-hook incident).
Infrastructure failures that would leave Cursor/Claude/Codex unable to run at
all **allow** the turn and shout a fix. Policy denials, crashes inside a live
guard, timeouts, and unknown payloads **block**.

Legend: **allow** = emit allow / exit 0 · **block** = deny / exit 2 · **warn** =
allow or continue with a loud user-facing message (stderr + doctor).

| Failure | Cursor | Claude Code | Codex | User-facing message (plain) |
| --- | --- | --- | --- | --- |
| Python missing / not executable | **allow** + **loud warn** | same | same | stderr + flag `~/.scope/alerts/hook_python_missing` + `activity.jsonl` event `hook.python_missing` with **stored `severity=high`** (ScopeBar / `scope watch` surface it); **doctor FAILED** until `scope repair` / `scope init`. Message: `Scope: Python missing — allowing this turn so your agent keeps working. Fix: scope doctor` |
| Interpreter moved / upgraded away (broken path) | **allow** + loud warn (same alert path) | same | same | same as missing Python |
| Guard crash / uncaught exception | **block** | **block** | **block** | `Scope: guard crashed — blocked for safety. Fix: scope doctor` |
| Guard timeout (bounded) | **block** | **block** | **block** | `Scope: guard timed out — blocked. Fix: scope doctor` |
| Malformed / non-object / oversized payload | **block** | **block** | **block** | `Scope: bad hook payload — blocked` |
| Unknown hook event | **block** | **block** | **block** | `Scope: unknown hook event — blocked` |
| Corrupt or missing Scope config / state | **warn** (defaults to balanced) | same | same | `Scope: config missing or corrupt; using balanced defaults. Fix: scope init` |
| `~/.scope` missing (hooks still registered) | **allow** + warn | **allow** + warn | **allow** + warn | `Scope home missing — allowing this turn. Fix: scope init` (same spirit as D051 stubs) |
| Scope uninstalled while agent still running | **allow** (D051 stubs) | **allow** (stubs / removed hooks) | **allow** | Stub allows; printed note: `Restart Cursor to finish removing Scope.` |
| Tampered launcher or hook config entry | **block** tool edits; doctor **fail** | same | same | Doctor: `Hooks were changed. Fix: scope repair` |

Timeouts never hang: the runner enforces a hard bound (`SCOPE_HOOK_TIMEOUT`,
default **8s** — owner-confirmed). Unexpected exit codes are normalized to **0**
(allow path) or **2** (deny path) with JSON (or Claude/Codex deny wire) on stdout.

**Missing-Python alert shape** (no Swift change required for basic surfacing):
ScopeBar already tails `activity.jsonl` and treats stored `severity=high` as a
high alert / notification. Optional later: add `hook.python_missing` to
ScopeBar’s Swift `SeverityClassifier.ruleBaseDeny` so old lines *without* a
stored severity still classify high.

## 5. Adapter-friendly seams (future — not built in Phase 1)

These are deliberate extension points; Phase 1 only notes them:

1. **Per-agent plugin adapters** — keep `AdapterId` + apply/status/guard modules
   as the seam; a later phase can load out-of-tree adapters without changing the
   hook runner contract (`stdin JSON → allow/deny wire`).
2. **MCP proxy guard** — optional process that sits in front of MCP stdio/HTTP
   servers; same policy engine, different transport. Hooks alone cannot see all
   MCP traffic today.
3. **Generic `scope run <agent>` wrapper** — expand today’s `scope run` shell wrap
   into a launcher that starts Cursor/Claude/Codex under a known env + integrity
   check (complements hooks when the provider skips them).

## 6. Phase 1 hardening map

| Control | Mechanism |
| --- | --- |
| Tamper detection | `~/.scope/integrity.json` hashes of launchers + Scope hook commands; `scope repair` / `scope init` restore |
| Fallbacks | Hook runner shim (missing Python → allow + high alert; crash/timeout/bad payload → block; never hang) |
| Agent config scope | Full tree: `.scope`, `.cursor`, creds. Files only: Claude/Codex settings/hooks/config listed above |
| Permissions | `~/.scope` dirs `0700`, files `0600` (launchers `0700`) |
| Secret redaction | Tokens / keys / passwords / `.env` values stripped from activity events |
| No shell injection | Hook commands are absolute launcher paths; env/python quoted with `shlex.quote`; inputs never interpolated into shell strings |
| Doctor | Interpreter (Homebrew **opt**, not Cellar), hooks, config, permissions, tamper, python-missing alert, ScopeBar, running-agent caveats; `--json`; non-zero on problems |
