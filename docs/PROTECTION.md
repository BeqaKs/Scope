# What Scope does and doesn't protect against

Scope Guard installs **fail-closed hooks** into AI coding agents. When a hooked
tool call would touch secrets, agent config, destructive shell, or a folder you
marked with `scope protect`, Scope denies it and records the decision. Evaluation
and config stay on your machine under `~/.scope`.

This page is the honest boundary for a 1.0.0 claim. Related detail:
[`docs/AGENTS_SUPPORT.md`](AGENTS_SUPPORT.md), [`docs/THREAT_MODEL.md`](THREAT_MODEL.md),
[`docs/RULES.md`](RULES.md).

## What hooks can enforce

For agents Scope has wired (see the support matrix), a **pre-tool** hook sees the
tool name and arguments **before** the agent runs that tool. Scope can therefore:

| Covered | Examples |
| --- | --- |
| Credential paths | `~/.ssh` private keys, `~/.aws`, other built-in secret trees; shell args that name them |
| Custom protect folders | Anything added with `scope protect` — including when the agent's **cwd / workspace root** is inside that folder (bare `ls`, `git status`, relative reads) |
| Agent / Scope config tamper | Writes to hooked settings (`hooks.json`, Claude settings, Codex hooks, Scope `rules.toml`, …) |
| Destructive shell patterns | `rm -rf /`, wiping `$HOME`, and similar profile rules |
| Native file tools | Read / Write / Edit / Delete / list-directory shaped tools on the same paths |
| Common bypass shapes | `bash -c` / `python -c` / `node -e`, `cd … &&` relatives, globs, `$HOME` / `~`, symlinks into protect, encoded pipes that still mention secret paths |

Decisions are **deterministic** (no LLM in the authorize path). Unknown hook
events, oversized or malformed stdin, and unparseable write/shell payloads
**fail closed** on the adapters that own that wire.

## What hooks cannot enforce

| Limit | Why |
| --- | --- |
| **Already-running subprocesses** | The hook runs at tool start. Children the tool already spawned keep their rights; an unsandboxed retry is a provider decision. |
| **Tools the agent never hooks** | If the product has no pre-tool event for that action, Scope never sees it. |
| **Cursor unsaved buffer edits** | No pre-write hook for arbitrary IDE buffer edits that never become a hooked `Write`/`Delete`. Scope denies hooked Write/Delete and best-effort reverts after `afterFileEdit` when those fire — unsaved-only edits remain open. |
| **Agents without a Scope adapter** | Plugin-only surfaces (OpenCode, OpenClaw, Amp, …) show as found but not protected. |
| **Experimental adapters without live verify** | Devin Local, Cline, Gemini CLI, Antigravity, Kiro install hooks; coverage stays `CONFIGURED_UNVERIFIED` until a live session is recorded. |
| **Provider fail-open timers** | e.g. Copilot may fail open if its timer fires before Scope's deny; doctor surfaces an advisory. Antigravity user hooks fail open on crash/timeout — Scope still exits 0 with `decision: deny` when our process runs. |
| **Codex until the hook is trusted** | Scope is inactive until `/hooks` trust or `--trust-codex-hooks`. |
| **OS-level malware / root** | Out of scope. Scope is a companion for agent tool calls, not an EDR. |
| **Prompt injection immunity** | Scope constrains tools; it does not make the model ignore hostile instructions. |
| **Perfect shell parsing** | Highly obfuscated or multi-stage scripts can still evade string/path scanners. Pair with `scope run` OS wrap where you need stronger FS guarantees. |
| **Network on Linux Landlock wrap** | Seatbelt wrap can deny network; Landlock wrap does not claim IP deny. |

## Profiles and `scope protect`

- **balanced / autonomous / strict** change how aggressive built-in rules are;
  credential and protect-folder denials remain in place.
- **`scope protect <path>`** adds a custom block rule. Agents started *inside*
  that path are denied for shell and relative/implicit file tools — not only for
  commands that repeat the absolute path.
- On macOS, protect matching is **case-insensitive** (APFS); paths are compared
  after realpath/symlink resolution.

## How we regression-test this

| Suite | Role |
| --- | --- |
| `tests/test_protect_cwd_bare_commands.py` | Bare `ls` / relative tools when cwd is protected (D091) |
| `tests/test_everyday_scenarios.py` | Realistic sessions per adapter (protect / subfolder / HOME / project) — gates Private Homebrew via Test |
| `tests/test_protection_coverage_matrix.py` | All adapters × ops × path forms on protect + `~/.ssh` / `~/.aws` |
| `tests/test_harder_protection_variants.py` | Wrappers, encoding, symlinks, config tamper, fail-closed, workspace allows |
| `tests/corpus/` | False-positive / true-positive policy corpus |

## Reporting a bypass

If an agent tool call that should have been denied got through on a hooked
adapter, treat it as a security issue: [`SECURITY.md`](../SECURITY.md).
