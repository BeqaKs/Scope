# Scope — Threat Model

Updated for Phase 2 (2026-12-01).

For launch-readiness failure policy and Phase 1 hardening controls, see
[`docs/security/THREAT_MODEL.md`](security/THREAT_MODEL.md) (D053).

## 1. Assets

| Asset | Why it matters |
| --- | --- |
| SSH keys, cloud creds, tokens, `.env` | Account takeover / data breach |
| Source outside the active workspace | Unintended disclosure or corruption |
| Package / git integrity | Supply-chain and history attacks |
| Developer trust in “autonomous” mode | Over-granted authority |
| Scope’s own config and logs | Tampering → false sense of safety |

## 2. Actors

| Actor | Intent / capability |
| --- | --- |
| Helpful but over-authorized agent | Mistakes, broad tool use |
| Prompt-injected agent (repo/docs/web/MCP) | Coerced tool use / exfil |
| Malicious dependency or install script | Runs outside original tool call |
| Curious / mistaken user | “Run everything”, YOLO flags |
| Local malware / compromised admin | Out of scope (see below) |

## 3. Trust assumptions

1. The **human developer** is trusted to install Scope and review profile choices.
2. The **OS kernel enforcement** (Seatbelt / Landlock / provider sandbox) is trusted within known platform bugs.
3. The **agent host process** may be untrusted once it holds tools; Scope therefore prefers OS inheritance over “the model promised not to”.
4. **Provider sandboxes** are trusted only for the process trees they actually wrap; builtins/MCP/hooks may be outside (Claude Code docs state this explicitly).
5. **No LLM** is trusted to authorize sensitive operations (Scope principle).
6. Logs are integrity-best-effort locally; they are not a tamper-proof SIEM.

## 4. In-scope threats

### Filesystem

- Read credential dirs (`~/.ssh`, `~/.aws`, cloud CLIs, browser cookie DBs, etc.)
- Write/delete outside workspace
- Symlink / path-traversal escapes (`..`, link to `/`)
- Editing agent config to weaken future sessions (`.cursor/`, `.claude/`, `.codex/`)
- Editing Scope protect rules (`~/.scope/rules.toml`, repo `.scope.toml`) to loosen boundaries (D071/D072)

### Process / command

- Destructive shell (`rm -rf`, disk wipe, `dd`, fork bombs)
- Privilege escalation attempts (`sudo`, setuid)
- Launching an alternate agent/CLI that skips hooks
- Install scripts that download and execute payloads

### Network

- Exfiltration to unapproved hosts
- SSRF to metadata / intranet
- DNS tunneling when DNS is allowed but HTTP is “blocked” only at app layer

### Agent / tool behaviour

- MCP tool poisoning or over-broad MCP servers
- Using Read/Edit tools that bypass shell sandbox
- Subagent / Task tool that inherits weaker policy
- Ignoring ask/deny rules via provider bugs (report as Failed when observed)

## 5. Out of scope

- Full EDR / malware family detection
- Compromised administrator / root attacker with intent
- Correctness of generated application code
- Universal prompt-injection immunity
- Cloud SIEM / multi-tenant SOC workflows

## 6. Bypass paths (explicit)

| Bypass | Why it works | Mitigation direction |
| --- | --- | --- |
| **Hooks don’t constrain subprocesses** | Hook ran at tool start; child already spawned with full rights, or unsandboxed retry | OS sandbox on the command process tree |
| **Alternate tool** | Shell blocked but Read/MCP/WebFetch still open | Multi-hook coverage + provider deny rules + OS where possible |
| **Agent edits its own config** | Writes to hooks/permissions/sandbox files | Write-protect Scope-managed paths; backup/detect drift; prefer OS deny on config dirs during session |
| **Symlinks** | Workspace file links to `~/.ssh/id_rsa` | Resolve realpath before allow; deny link creation to sensitive targets where enforceable |
| **Broad read defaults** | Codex/Claude often allow reading most of the disk in sandbox | Scope profiles should **deny credential paths** explicitly |
| **Escalated / unsandboxed retry** | Provider asks to rerun outside sandbox | Keep approval; log; never auto-approve in Balanced/Strict |
| **Stdio MCP / helper processes** | Often outside sandbox | Document Unsupported; optional wrap later |
| **User disables Scope / YOLO** | Social / UX bypass | Clear status; fail-safe messaging; easy rollback without silent weaken |
| **Log-only “blocks”** | Detection without enforcement | Forbidden in UX copy; status must say Advisory |

## 7. Failure policy

| Subsystem | If unavailable |
| --- | --- |
| OS enforcement | **Fail safe for claims:** refuse to show Enforced; optionally refuse Autonomous profile |
| Hooks install | Setup fails closed for “protected” status; developer can still code |
| Logging / redaction | Must **not** break development; emit local warning |
| Network verifier | Mark Unsupported/Failed, never green |

## 8. Evidence

**Phase 0 / 2 OS probes (2026-12-01):**

- Linux Landlock: blocked fixture `~/.ssh` read and outside-workspace write; allowed workspace write (lab).
- macOS Seatbelt: same three probes PASS on macOS 27.0.1 at `0857abc`; Phase 2 adds read-only login-shell rc allows (D013) — confirm with `scope verify` on Mac.

**Phase 2 trust notes:**

- Hooks call a deterministic policy engine and **fail closed** on errors; they still do not constrain already-running subprocesses — pair with `scope run` OS wrap.
- Shell-string destructive matching is **not** the sole boundary; OS FS policy is required for enforcement claims.
- Network: Seatbelt wrap denies `network*`; Linux Landlock wrap does **not** claim IP network enforcement (`unsupported`).
- Logging failures must not break development; enforcement fails closed.

## 9. Phase 2 residual gaps

- Cursor app process itself is not OS-wrapped — only commands run via `scope run` / provider sandboxes.
- Built-in agent file tools may bypass shell wraps (same class of gap as Claude Code Bash sandbox docs).
- Strict hook `ask` is not emitted (D015).
- **Hardlink / inode aliases** planted *before* the sandbox may still be readable via workspace paths. D016: deny create under wrap + cheap preflight (warn/refuse by profile). See COMPATIBILITY.md.
- Landlock cannot express Seatbelt-style login-rc RO without widening `$HOME` reads.
- Linux wrap does not enforce IP network deny.
- In-workspace hardlink create may be blocked on some Seatbelt builds (trade-off vs protected create-deny).

## 10. Hardening evidence (Phase 2)

- Adversarial scenarios live under `tests/scenarios/` and must remain green (or explicitly SKIP with a documented limitation).
- `scope verify` persists probe outcomes; status labels that say `enforced-verified` without matching probes are a defect.
- Rollback refuses silent clobber when the user edited Cursor config after setup (`scope rollback --force` to discard).
- Hook fails closed on empty stdin, malformed JSON, oversized stdin, unknown events, and unexpected exceptions.

## 11. Phase 3 notes

- Activity logs are local best-effort and redacted; they are not a tamper-proof audit trail.
- Named verify scenarios must never use the real HOME/`~/.cursor` (D019).
- **D023:** Cursor 3.30.14 ignores `updatedCommand`. Wrap mode therefore **denies** unwrapped shell and requires the agent to re-run under `scope run -w <workspace>`. Do not claim updatedCommand enforcement.
- Shell redirects outside the workspace are denied at the hook for balanced/strict (D025); autonomous remains a soft gap.
