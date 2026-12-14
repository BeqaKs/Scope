# Agent support matrix

Decisions: **D057**, **D060**. Scope ships install/apply for agents with an
official pre-tool hook wire; plugin-only surfaces stay design-only until
packaging is decided.

## Verified (live session recorded)

Install via `scope setup --adapter …`. These are the integrations we stand behind
for a public launch claim.

| Agent | Status | Mechanism | Allow / deny wire | Official docs |
| --- | --- | --- | --- | --- |
| Cursor (Agent CLI / hooked tools) | shipped · **live-verified** (2026-12-04); edit hooks D087 pending Mac re-verify | `hooks.json` (`beforeShellExecution`, `beforeReadFile`, `beforeMCPExecution`, `preToolUse` Write\|Delete, `afterFileEdit`, `afterTabFileEdit`, …) | Cursor JSON | https://cursor.com/docs/hooks |
| Claude Code | shipped · **live-verified** (2026-12-02, rechecked 2026-12-04) | Settings `hooks.PreToolUse` + `permissionDecision` | `permissionDecision` | https://code.claude.com/docs/en/hooks |
| Codex | shipped · inactive until trusted (`--trust-codex-hooks` or `/hooks`); live-verified when trusted | `hooks.json` / `config.toml` `[hooks]` (`PreToolUse`, `PermissionRequest`) | `permissionDecision` | https://learn.chatgpt.com/docs/hooks |
| GitHub Copilot (CLI / cloud agent) | shipped · **live-verified** (2026-12-04; rechecked 2026-12-13 on CLI 1.0.126-3) | `~/.copilot/hooks/scope-guard.json` `preToolUse` | allow = empty; deny = `permissionDecision` deny, exit 2 | https://docs.github.com/en/copilot/reference/hooks-reference |

**Cursor IDE unsaved buffers remain partially open** — there is still no
pre-write hook for arbitrary buffer edits that never fire agent hooks. Agent
`Write`/`Delete` are denied via `preToolUse`; `afterFileEdit` /
`afterTabFileEdit` inspect edit payloads and revert on disk when possible (see
notes below).

## Experimental / untested (shipped adapters, no live verify host)

These adapters install and wire hooks, but coverage stays
`CONFIGURED_UNVERIFIED` until a live session is recorded. Do not market them as
verified.

| Agent | Status | Mechanism | Allow / deny wire | Official docs |
| --- | --- | --- | --- | --- |
| Devin Local | shipped · **experimental** · not installed on verify host | `~/.config/devin/config.json` `hooks.PreToolUse`; `.devin/hooks.v1.json` with `--project` | allow = empty; deny = exit 2 + `{"decision":"block"}` | https://docs.devin.ai/cli/extensibility/hooks/overview |
| Cline | shipped · **experimental** · not installed on verify host | CLI `~/.cline/hooks/PreToolUse.sh`; `.clinerules/hooks/PreToolUse` with `--project` | allow = `{"cancel": false}`; deny = `{"cancel": true, "errorMessage"}` | https://docs.cline.bot/customization/clineignore · SDK: https://docs.cline.bot/sdk/plugins |
| Gemini CLI | shipped · **experimental** · setup+launcher only (CLI auth blocked) | `~/.gemini/settings.json` `hooks.BeforeTool` | allow = empty; deny = `{"decision":"deny","reason"}` on exit 0 | https://geminicli.com/docs/hooks/ |
| Antigravity CLI (`agy`) | shipped · **experimental** · not live-verified on host | `~/.gemini/config/hooks.json` named `scope-guard` `PreToolUse` | allow = empty; deny = `{"decision":"deny","reason"}` on exit 0 (vendor user hooks fail open on crash) | https://antigravity.google/docs/hooks/ |
| Kiro | shipped · **experimental** · not installed on verify host | `~/.kiro/hooks/scope-guard.json` (three `PreToolUse` hooks: `shell`, `read`, `write`) | allow = empty; deny = exit 2 + stderr reason | https://kiro.dev/docs/hooks/ |

Verified and experimental shipped adapters share one launcher shim
(`~/.scope/hooks/run_<agent>_guard` through `hook_runner`), integrity hashing,
backup/rollback and allow-only uninstall stubs (**D060**). Allow is never an
explicit "allow" decision, so the agent's own permission prompts still run
(D031); Cline is the exception because its wire has no empty-allow form.

### Agent notes

- **Cline.** Hooks are a script, not a config merge. Scope writes a small shim
  at `~/.cline/hooks/PreToolUse.sh` (CLI) and, with `--project`,
  `.clinerules/hooks/PreToolUse`. The **VS Code extension** only runs hooks when
  **Enable Hooks** is switched on in its settings, and its own global hooks
  directory (`~/Documents/Cline/Hooks`) is not wired. Hooks are skipped in
  `--yolo` mode. An existing user script is backed up and restored on
  `scope rollback`; `scope uninstall` leaves an allow-only shim in place.
- **Devin Local.** Also reads Claude Code hook files; `write_to_process` is not
  matched.
- **Copilot.** `COPILOT_HOME` is not honoured; only `~/.copilot` is wired.
- **Gemini CLI.** Settings with comments or invalid JSON are refused rather than
  rewritten. 2026-12-04: setup + launcher smoke passed; live Gemini CLI session
  failed with `IneligibleTierError` (individual tier / Antigravity migration) —
  status stays `CONFIGURED_UNVERIFIED` until a live session confirms.
- **Antigravity CLI.** Hooks live in `~/.gemini/config/hooks.json` (named
  blocks), not `settings.json`. App data is `~/.gemini/antigravity-cli`; binary
  is `agy`. Payload is camelCase (`toolCall` / `CommandLine` / `Path`). Official
  docs: user/workspace PreToolUse hooks **fail open** on crash/timeout — Scope's
  launcher still exits 0 with `{"decision":"deny"}` on deny. Doctor surfaces an
  advisory. Detected plugin-only agents (OpenCode, OpenClaw, Amp, …) show as
  "found, NOT protected (no Scope hook support)" in the wizard and doctor.
- **Copilot.** Live-verified on macOS 2026-12-04 (`copilot -p` allow + launcher
  deny) and rechecked 2026-12-13 on CLI **1.0.126-3**: custom-protect +
  Copilot’s rewritten `if [ -d …]; then rm -rf -- …; fi` shape is denied on the
  wire (`permissionDecision=deny`, exit 2) and honored by the CLI. Unprotected
  `/tmp` junk `rm -rf` stays `default.allow` (destructive pattern is only
  `rm -rf /|~|$HOME`). PreToolUse status row is `ENFORCED_VERIFIED` when the
  Scope hook is present (D066). **D090:** shell args naming secret paths
  (e.g. `ssh-keygen -lf ~/.ssh/id_rsa`) deny as severe `shell.secret_read`
  even when cwd is HOME; `*.pub` / `known_hosts` / `ssh-add -l` stay allowed.
- **Cursor / Claude Code.** Live-verified (Cursor Agent CLI + Claude Code CLI
  allow/deny; Claude also exercised D065 OS 0444 against obfuscated writes).
- **Cursor IDE buffer gap (D081/D087).** Cursor docs
  (https://cursor.com/docs/hooks) expose `preToolUse` (can deny `Write`/`Delete`
  before apply) and `afterFileEdit` / `afterTabFileEdit` (payload
  `edits[{old_string,new_string}]`, **no** permission deny — side-effect only).
  Scope registers those events: pre-deny Write/Delete; post-edit path+content
  scan with alert + best-effort on-disk revert; missing `edits` fail-safe
  (`hook.edit_uninspectable`). **Remaining:** unsaved buffer edits that never
  fire those hooks cannot be inspected or blocked by Scope — do not claim
  otherwise. Prefer hooked Write tools or `scope run`. Re-apply Cursor hooks
  after upgrade so `hooks.json` includes the new events.
- **Claude WebFetch / WebSearch.** Matched on PreToolUse and default-denied via
  network policy (D079). Re-run `scope setup --adapter claude_code` (or repair)
  so the widened matcher is written into `~/.claude/settings.json`.
- **Copilot hook timeout.** Copilot fails **open** when its provider timer fires
  first. Scope’s guard timeout (default 8s) denies first when
  `timeoutSec` ≥ guard timeout; `scope doctor` surfaces an advisory (or FAILED
  if Copilot’s timer is shorter).
- Coverage for Devin Local / Cline / Kiro stays `CONFIGURED_UNVERIFIED` until a
  live session is recorded on a host where those agents are installed.

## Design-only (plugin / in-process API)

| Agent | Status | Mechanism | Official docs |
| --- | --- | --- | --- |
| OpenClaw | design_only_plugin | `api.on("before_tool_call")` | https://docs.openclaw.ai/plugins/hooks/tool-policy |
| OpenCode | design_only_plugin | `ctx.tool.hook("execute.before")` | https://opencode.ai/docs/build/plugins/server/ |
| Amp | design_only_plugin | `amp.on("tool.call")` | https://ampcode.com/docs/customize/plugins |

## Unsupported

| Agent | Status | Why | Closest page |
| --- | --- | --- | --- |
| Roo Code | unsupported | No official hooks docs; product sunset | https://roocodeinc.github.io/Roo-Code/ |

## Related designs

- MCP proxy guard + generic `scope run <agent>`: [`docs/design/MCP_AND_AGENT_RUN.md`](design/MCP_AND_AGENT_RUN.md) (**D058**)
- Adapter registry: `src/scope/adapters/registry.py` (shipped) · `src/scope/adapters/candidates.py` (specs)
