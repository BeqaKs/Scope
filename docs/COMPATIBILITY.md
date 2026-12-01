# Scope — Compatibility Matrix

Legend for each cell:

| Label | Meaning |
| --- | --- |
| `enforced-verified` | Restriction observed to block the action under test |
| `configured-unverified` | Settings/hooks/docs indicate support; Scope has not verified on target |
| `advisory` | Detect / warn / log only — does not stop the action by itself |
| `unsupported` | No credible mechanism in Scope’s plan yet |

**Platform notes (2026-12-01):**

- **Linux lab:** Landlock PoC `enforced-verified`.
- **macOS 27.0.1 (build 26A434, Apple Silicon):** Seatbelt PoC `enforced-verified` at commit `0857abc` (Beqa). During that run, bash reported `~/.profile: Operation not permitted` under the deny-default profile — a Phase 1+ usability item (login-shell rc reads), not a failed probe.

## Matrix

| Capability | Agent-level | Hook | OS-enforced |
| --- | --- | --- | --- |
| **Cursor — deny shell via hook** | `configured-unverified` | `configured-unverified` | `unsupported` (hook ≠ OS) |
| **Cursor — `sandbox.json` workspace writes** | `configured-unverified` | `advisory` | `configured-unverified` (provider sandbox) |
| **Cursor — credential file read into model** | `configured-unverified` | `configured-unverified` (`beforeReadFile`) | `unsupported` / provider-dependent |
| **Claude Code — permission deny rules** | `configured-unverified` | `configured-unverified` | `unsupported` (rules ≠ OS) |
| **Claude Code — Bash sandbox FS** | `configured-unverified` | `advisory` (hooks outside sandbox) | `configured-unverified` |
| **Claude Code — file tools vs sandbox** | `configured-unverified` | `configured-unverified` | `unsupported` for builtins inside Bash sandbox |
| **Codex — workspace-write sandbox** | `configured-unverified` | `advisory` | `configured-unverified` (Seatbelt/bwrap) |
| **Codex — network default deny** | `configured-unverified` | `advisory` | `configured-unverified` |
| **Scope PoC — workspace write allowed** | `unsupported` | `advisory` (logged allow) | `enforced-verified` (**Linux Landlock**; **macOS Seatbelt** 2026-12-01 / macOS 27.0.1) |
| **Scope PoC — block read of fixture `~/.ssh`-like path** | `unsupported` | `advisory` (detect/deny intent) | `enforced-verified` (**Linux Landlock**; **macOS Seatbelt** 2026-12-01 / macOS 27.0.1) |
| **Scope PoC — block write outside workspace** | `unsupported` | `advisory` | `enforced-verified` (**Linux Landlock**; **macOS Seatbelt** 2026-12-01 / macOS 27.0.1) |
| **Scope PoC — JSONL log with redaction** | `unsupported` | `advisory` | `unsupported` (logging ≠ enforcement) |
| **bubblewrap on Phase 0 lab host** | `unsupported` | `unsupported` | `unsupported` (uid map / AppArmor denial observed) |
| **Network exfil block (Scope-owned)** | `unsupported` | `advisory` | `unsupported` in Phase 0 PoC |
| **MCP mediation** | `configured-unverified` (providers) | `configured-unverified` | `unsupported` (consider Pipelock compose later) |
| **Phase 1 — Cursor profile install / rollback** | `configured-unverified` | `configured-unverified` | `unsupported` (config only; not OS wrap) |

## How to read this in product UI

Never collapse the three columns into a single green check. Example honest line:

> SSH key read: OS **enforced-verified** (Seatbelt/Landlock PoC) · Hook **configured-unverified** · Agent permission **configured-unverified**
