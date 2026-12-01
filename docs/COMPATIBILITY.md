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
