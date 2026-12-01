# Scope — Compatibility Matrix (Phase 0)

Legend for each cell:

| Label | Meaning |
| --- | --- |
| `enforced-verified` | Restriction observed to block the action under test |
| `configured-unverified` | Settings/hooks/docs indicate support; Scope has not verified on target |
| `advisory` | Detect / warn / log only — does not stop the action by itself |
| `unsupported` | No credible mechanism in Scope’s plan yet |

**Platform note:** Linux results below are from the Phase 0 lab (2026-12-01). macOS cells that depend on Seatbelt are **NOT YET VERIFIED ON macOS**.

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
| **Scope PoC — workspace write allowed** | `unsupported` | `advisory` (logged allow) | `enforced-verified` on **Linux Landlock**; `configured-unverified` on **macOS Seatbelt** |
| **Scope PoC — block read of fixture `~/.ssh`-like path** | `unsupported` | `advisory` (detect/deny intent) | `enforced-verified` on **Linux Landlock**; `configured-unverified` on **macOS Seatbelt** |
| **Scope PoC — block write outside workspace** | `unsupported` | `advisory` | `enforced-verified` on **Linux Landlock**; `configured-unverified` on **macOS Seatbelt** |
| **Scope PoC — JSONL log with redaction** | `unsupported` | `advisory` | `unsupported` (logging ≠ enforcement) |
| **bubblewrap on Phase 0 lab host** | `unsupported` | `unsupported` | `unsupported` (uid map / AppArmor denial observed) |
| **Network exfil block (Scope-owned)** | `unsupported` | `advisory` | `unsupported` in Phase 0 PoC |
| **MCP mediation** | `configured-unverified` (providers) | `configured-unverified` | `unsupported` (consider Pipelock compose later) |

## How to read this in product UI (future)

Never collapse the three columns into a single green check. Example honest line:

> SSH key read: OS **enforced-verified** (Landlock) · Hook **advisory** · Agent permission **configured-unverified**
