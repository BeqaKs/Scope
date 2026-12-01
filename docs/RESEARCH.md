# Scope — Research (Phase 0)

**Access date for all URLs in this document:** 2026-12-01  
**Lab machine:** Linux 6.8 (Ubuntu), 5.6 GiB RAM. macOS claims are **NOT YET VERIFIED ON macOS**.

## 1. Coding-agent security surfaces

### 1.1 Cursor

Primary docs:

| Topic | URL |
| --- | --- |
| Agent security overview | https://cursor.com/docs/agent/security |
| Run modes / approvals | https://cursor.com/docs/agent/security/run-modes |
| Hooks | https://cursor.com/docs/hooks |
| `sandbox.json` | https://cursor.com/docs/reference/sandbox |
| `permissions.json` | https://cursor.com/docs/reference/permissions |

**Hooks.** Defined in `~/.cursor/hooks.json` and/or `<workspace>/.cursor/hooks.json`. Command hooks receive JSON on stdin and return JSON on stdout. Relevant permission hooks for Scope:

- `beforeShellExecution` / `beforeMCPExecution` — return `permission: allow|deny|ask`
- `beforeReadFile` / `beforeTabFileRead` — can deny file reads into model context
- `preToolUse` — generic tool gate
- Exit `2` ≡ deny; other non-zero exits fail **open** unless `failClosed: true`

Hooks are agent-loop interception. They do **not** by themselves constrain a subprocess that already started, an alternate tool path that skips the hooked stage, or OS-level file/network access for unsandboxed commands.

**Run modes.** Auto-review (sandbox + classifier), Allowlist, Run Everything. Sandboxed shell can work in the project while blocked from protected paths and arbitrary network; some commands escalate out of sandbox with approval.

**`sandbox.json`.** Controls sandbox mode (`workspace_readwrite`, `workspace_readonly`, `insecure_none`), extra read/write paths, `readBoundary`, temp-write behaviour, network-related fields. Per-user and per-repo files merge; team admin / hardcoded rules cannot be weakened by local files.

**`permissions.json`.** MCP and terminal allowlists plus `autoRun` classifier guidance. Overrides in-app allowlists when present. Precedence: team admin > permissions.json > IDE settings.

**Implication for Scope:** Cursor already exposes hooks, sandbox config, and allowlists. Scope’s value is coordinated profiles, backup/rollback, verification that OS/sandbox boundaries actually hold, and honest status (agent vs hook vs OS).

### 1.2 Claude Code

Primary docs:

| Topic | URL |
| --- | --- |
| Permissions | https://code.claude.com/docs/en/permissions |
| Hooks reference | https://code.claude.com/docs/en/hooks |
| Hooks guide | https://code.claude.com/docs/en/hooks-guide |
| Sandboxed Bash | https://code.claude.com/docs/en/sandboxing |
| Sandbox environments | https://code.claude.com/docs/en/sandbox-environments |

**Permissions.** Allow / ask / deny rules; evaluation order deny → ask → allow. Rules are enforced by Claude Code, not by the model. Managed / enterprise settings can take precedence.

**Hooks.** Lifecycle hooks including `PreToolUse`. Hook output can deny, ask, or allow, but **deny/ask permission rules still win** over a hook that returns allow. Hooks run **outside** the Bash sandbox.

**Sandbox.** Optional OS-enforced boundary around shell commands (and their children) via `@anthropic-ai/sandbox-runtime`. Defaults: writes limited to cwd + temp + allowWrite; reads often broad (including credentials unless `denyRead` / credentials settings); network via local proxy + domain lists. Built-in file tools, MCP, and hooks are **not** covered by the Bash sandbox. Native Windows is unsandboxed unless WSL2.

**Implication for Scope:** Strong native sandbox for Bash; Scope should configure and verify it, not reimplement it, and must call out that Read/Edit/MCP bypass the Bash sandbox.

### 1.3 Codex (CLI / IDE)

Primary docs:

| Topic | URL |
| --- | --- |
| Approvals & security | https://learn.chatgpt.com/docs/agent-approvals-security |
| Sandbox overview | https://learn.chatgpt.com/docs/sandboxing |
| Config basics | https://learn.chatgpt.com/docs/config-file/config-basic |
| CLI reference | https://learn.chatgpt.com/docs/cli/reference.md |

**Two layers:** `sandbox_mode` (technical boundary) and `approval_policy` (when to ask). Common modes: `read-only`, `workspace-write`, `danger-full-access`. Approvals: `on-request`, `never` (`untrusted` retired). Auto-review can review escalations without changing the sandbox.

**OS backends (from OpenAI docs and public writeups):**

- macOS: Seatbelt via `sandbox-exec` (**NOT YET VERIFIED ON macOS** by Scope)
- Linux / WSL2: bubblewrap (`bwrap`); AppArmor userns restrictions can break unprivileged userns — Codex documents Ubuntu 24.04 profile workarounds
- Windows: native sandbox / MXC migration path

Public analysis (e.g. https://www.antm.ai/articles/codex-sandbox-explained-seatbelt-bubblewrap-network-proxy-limits, accessed 2026-12-01) notes broad default reads, `.git`/`.codex` often write-protected, network off by default, and MCP stdio servers often outside the sandbox.

**Implication for Scope:** Codex already ships OS enforcement. Scope should detect/configure/verify rather than replace, and still add credential-read hardening where Codex leaves broad reads.

## 2. macOS enforcement options

| Mechanism | Role | Notes | Scope Phase 0 status |
| --- | --- | --- | --- |
| **Seatbelt / `sandbox-exec`** | Kernel MAC profile on a process tree | Deprecated CLI warning, still the practical way to apply custom SBPL to arbitrary CLI processes; child processes inherit | PoC profile + `scripts/poc_macos.sh` written; **NOT YET VERIFIED ON macOS** |
| **App Sandbox** | Entitlement-based app confinement | Requires signed entitlements; not a general wrapper for third-party agent CLIs | Unsupported for Scope MVP |
| **Endpoint Security (ES)** | Authorize/notify process & file events | Needs Apple’s restricted ES entitlement + FDA; macOS 27 descendant client discussed as Seatbelt alternative (e.g. openai/codex#38028); IP networking not covered by ES | Research only; **NOT YET VERIFIED ON macOS** |
| **TCC** | User consent for Documents/Desktop/Downloads, camera, etc. | Does **not** protect `~/.ssh`, `~/.aws`, or arbitrary dotfiles | Advisory awareness only |
| **Network Extension / content filter** | Flow-level allow/deny | System extension; heavy for indie MVP | Deferred |
| **`pf` / DNS blocks** | Host firewall / resolver policy | Used by some agent sandboxes (e.g. Hazmat); requires careful privilege and restore | Deferred |

Useful explainers:

- https://bxsandbox.app/sandbox-exec-macos (accessed 2026-12-01)
- https://github.com/apple/containerization/issues/737 (accessed 2026-12-01)

**PoC choice for macOS:** Seatbelt profile applied with `sandbox-exec`, denying reads of a fake `~/.ssh`-like path and writes outside the workspace, while allowing a normal workspace write. Expected output is documented in `poc/README.md` and marked unverified until Beqa runs `scripts/poc_macos.sh`.

**Mac run note (2026-12-01):** Beqa’s first `scripts/poc_macos.sh` on macOS 27.0.1 exited `returncode=-6` (SIGABRT) with empty stdout/stderr. `sandbox-exec` itself worked under `(allow default)`. The profile was rewritten (Cryptex/dyld paths, sysctl/mach, metadata traversal, `realpath` for `/var/folders`) — still **NOT YET VERIFIED ON macOS** pending rerun.

## 3. Linux enforcement options (lab observations)

| Mechanism | Available on lab? | Observed result |
| --- | --- | --- |
| **bubblewrap (`bwrap` 0.9.0)** | Binary present | **Failed:** `bwrap: setting up uid map: Permission denied` with `kernel.apparmor_restrict_unprivileged_userns=1`. Matches Codex’s Ubuntu AppArmor guidance. Not used for verified enforcement on this host. |
| **Landlock (ABI 4)** | Kernel 6.8, syscall works without root | **Verified:** after `PR_SET_NO_NEW_PRIVS` + ruleset, workspace read/write succeeded; read of fixture `fake_home/.ssh/id_rsa` returned `PermissionError`; write outside workspace returned `PermissionError`. |
| **seccomp-only** | Possible | Not sufficient alone for path policy |
| **Docker / microVM** | Against hard limits | Out of scope for Phase 0 on this machine |

**PoC choice for Linux:** Landlock-based runner (no Docker, no bwrap). Document that many agent products prefer bwrap when AppArmor allows it.

## 4. Network enforcement options

| Option | Strength | Cost / friction | Phase 0 |
| --- | --- | --- | --- |
| Agent sandbox network deny / domain allowlists (Cursor, Claude, Codex) | Good when command runs **inside** that sandbox | Provider-specific; bypass if tool runs unsandboxed | Prefer configure + verify |
| Local HTTP(S) egress proxy (Pipelock-style, mitm) | Content inspection, MCP mediation | TLS intercept complexity; only traffic that uses the proxy | Complementary, not MVP core |
| OS network namespace / seccomp `connect` | Strong for sandboxed children | Needs userns/bwrap or equivalent | Blocked on this lab for bwrap |
| Seatbelt `(deny network*)` / selective allow | Strong for that process tree on macOS | Coarse without proxy | Planned in macOS PoC profile (**unverified**) |
| Host `pf` / iptables | System-wide | Privilege + restore risk | Deferred |

**Scope stance:** filesystem + process boundaries first; network via native agent sandbox settings and later optional proxy. Never claim network block without a safe verification probe (e.g. connect to a local closed port or documented allowlist miss — never to malicious hosts).

## 5. Feasibility conclusions

1. **Genuine OS enforcement is feasible** on Linux via Landlock without root (verified on this machine).
2. **macOS path is Seatbelt/`sandbox-exec` for Phase 0/1**, accepting deprecation risk; ES is a longer-term research track.
3. **Hooks are necessary but not sufficient**; Scope must always label agent / hook / OS layers separately.
4. **First product integration should configure Cursor** (hooks + `sandbox.json` + `permissions.json` + verification), because that matches the MVP “one integration” and Beqa’s primary workflow; Claude Code and Codex follow with adapters that reuse the same core policy model.
5. **bubblewrap is not reliable on this lab** until AppArmor userns policy is adjusted; Landlock is the honest Linux demo here.

## 6. Open questions for review

- Should Scope ever wrap the **entire** agent process (Claude “sandbox environment” / aisan / Hazmat style), or only shell tools?
- Accept Seatbelt deprecation for MVP, or invest early in ES entitlement strategy?
- How aggressively to deny **reads** of credential paths by default (stricter than Codex/Claude defaults)?
