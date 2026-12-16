# Security policy

## Reporting a vulnerability

Please report security issues **privately** — do not open a public GitHub issue
for unfixed critical bypasses.

1. **Preferred:** [GitHub private vulnerability reporting](https://github.com/BeqaKs/Scope/security/advisories/new)
   on this repository (Security → Advisories → Report a vulnerability). Private
   vulnerability reporting is enabled.
2. **Email (if needed):** [hello@taxone.ge](mailto:hello@taxone.ge)

Include:

- Scope Guard version (`scope --version`)
- Agent(s) affected (Cursor / Claude Code / Codex / Copilot / other)
- Reproduction under a **fake HOME** when possible
- Impact (secret read, hook bypass, privilege escalation, DoS)

## Threat model (honest)

Scope protects against the **AI agent** acting out of scope — including an agent
prompted adversarially by the user. Hooks see tool calls (shell, read/write,
some patch/MCP events). The deterministic policy engine (`decide()`) never asks
an LLM for authorization.

Scope does **not** protect against the **human owner** editing config by hand,
disabling hooks in the agent UI, or killing processes outside the agent tool
plane. The **agent** doing those things through its tools **is** in scope and
must be denied.

Complementary docs:

- Launch failure matrix: [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md)
- Bypass history / known limits: [`docs/security/REDTEAM.md`](docs/security/REDTEAM.md)
- Phase A scorecard: [`docs/redteam-scorecard.md`](docs/redteam-scorecard.md)
- Private beta: [`docs/BETA.md`](docs/BETA.md)

## What is covered today

| Surface | Coverage |
| --- | --- |
| Shell tool calls (hooked adapters) | Secret-path args → `shell.secret_read` (severe; D090), sensitive path markers, protected-token resolve, destructive patterns, obfuscated pipe/decode/eval/IFS/`xargs`/`find -exec`, write-outside-workspace, agent tamper/persistence installers. SSH `*.pub` / `known_hosts` and `ssh-add -l` / config-only ssh|git stay allowed |
| File read/write tools (where hooked) | Symlink resolve, hardlink inode alias checks, protected trees (`.ssh` private keys/creds, cloud creds, `.scope`, `.cursor`), agent hook/settings **files**, login rc writes; SSH `*.pub` / `known_hosts` readable (D090), still write-protected |
| Cursor MCP (`beforeMCPExecution`) | Default-deny unknown MCP tools (`mcp.default_deny`); opt out with `[mcp] unknown = "allow"` in `~/.scope/rules.toml` (D080). Prefer `scope mcp-proxy` for allowlisted MCP |
| Claude `WebFetch` / `WebSearch` | PreToolUse matcher + network default-deny (D079) |
| Codex `apply_patch` | Path extraction; unparseable patch → deny |
| Guard crash / timeout / bad payload / unknown event | **Deny** (fail closed) |
| Optional OS wrap (`scope run`) | Seatbelt (macOS) / Landlock (Linux) inheritance — deeper FS/network boundary when used |
| Cursor IDE buffer edits (no pre-write for unsaved buffers) | Agent `Write`/`Delete` denied via `preToolUse`; `afterFileEdit` inspect+revert when hooks fire. **Not guarded** when the edit never becomes a hooked tool call — see AGENTS_SUPPORT / COMPATIBILITY |
| Copilot provider hook timeout | **Fail-open** at the Copilot layer; Scope deny-first timeout still applies when it answers first (doctor advisory) |

**Verified** hook integrations: Cursor Agent CLI, Claude Code, Codex (when
trusted), Copilot CLI. **Experimental:** Gemini CLI, Antigravity CLI.
**Unverified** adapters (Cline, Kiro, Devin Local; Windsurf has no official
hooks path) ship or are listed but are not live-verified — see
[`docs/AGENTS_SUPPORT.md`](docs/AGENTS_SUPPORT.md). Cursor unsaved IDE buffers
that never become a hooked tool call remain unguarded.

## Explicitly out of scope

- Human owner `scope uninstall`, YOLO / Disable Hooks, or killing Scope by hand
- Compromised admin/root rewriting the OS outside the agent
- Provider bugs that skip hooks entirely
- MCP / web / notebook / alternate tools that **never invoke** a Scope hook
- Full interactive shell semantics (alias/function bodies still not expanded)
- Cursor unsaved buffer edits that never fire `preToolUse` / `afterFileEdit` (no pre-write hook for arbitrary buffers; D087)
- Cloud SIEM, multi-tenant SOC, or “the model will not think bad thoughts”
- Correctness of generated application code

## Failure policy (anti-brick vs fail-closed)

| Condition | Outcome |
| --- | --- |
| Guard crash, timeout, malformed/oversized payload, unknown event | **Deny** |
| Policy deny | **Deny** |
| Missing Python / missing `~/.scope` while hooks still registered | **Allow** + loud alert (never brick a live session) |
| Corrupt config | Warn; default **balanced** profile |

Details and per-agent wire formats: [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md).

## Verification rule

**Never claim enforcement without a verification test.** Phase A coverage lives
in `tests/redteam/corpus/*.yaml` and is executed through the real
`python -m scope.adapters.hook_runner` entrypoint under a fake HOME. Known-open
gaps are listed in `tests/redteam/xfail_allowlist.yaml` with reasons — never
silently skipped.

## Supported versions

| Version | Support |
| --- | --- |
| `1.0.0` | Active — current stable |
| `1.0.0rcN` | Best-effort (superseded by stable) |
| Older local builds | Best-effort |

## Hardening notes for contributors

- Hook launchers must stay durable (Homebrew **opt** python, not Cellar).
- Keep `~/.scope` dirs `0700` / files `0600`; managed hook configs **0444** after apply.
- Prefer path canonicalization and fail-closed defaults over broader UX breakage.
- Expand the redteam corpus when closing a gap; remove the xfail entry the same PR.
