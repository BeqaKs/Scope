<div align="center">

<img src="https://raw.githubusercontent.com/BeqaKs/Scope/main/docs/images/scope-bar-icon.png" alt="Scope Guard" width="160">

# Scope Guard

**Autonomy, within boundaries.**

Keep AI coding agents useful without giving them free rein over secrets,<br />
agent config, or destructive shell. Scope installs fail-closed hooks so
risky actions get denied, not quietly allowed.

[![CI](https://img.shields.io/github/actions/workflow/status/BeqaKs/Scope/test.yml?branch=main&style=flat-square&label=CI)](https://github.com/BeqaKs/Scope/actions/workflows/test.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue?style=flat-square)](https://github.com/BeqaKs/Scope/blob/main/LICENSE)
[![Platform](https://img.shields.io/badge/platform-macOS-111111?style=flat-square)](https://github.com/BeqaKs/Scope/blob/main/docs/INSTALL.md)

<br />

<img src="https://raw.githubusercontent.com/BeqaKs/Scope/main/docs/images/scopebar-menu.png" alt="ScopeBar menu: On Guard, severity counts, and a live watch log" width="320" />

<sub>ScopeBar on the menu bar. The same decisions show up in <code>scope activity</code>.</sub>

</div>

## What Scope does

AI coding agents can read SSH keys, rewrite their own permissions, or run a
destructive shell command before you notice. Scope Guard is a local companion
that wraps those agents with fail-closed hooks: out-of-bounds tool calls are
denied and recorded.

You keep the autonomy you want inside the project. Scope draws the boundary
around secrets, agent config, and the commands that should never run
unsupervised. Evaluation, config, and activity stay on your Mac under
`~/.scope` — there is no mandatory account, backend, or telemetry.

## Get started

Install the CLI (pick one), then run the wizard:

```bash
# Homebrew (macOS; ScopeBar cask optional)
brew install beqaks/tap/scope-guard
brew install --cask beqaks/tap/scope-bar

# PyPI
pip install getscope
# or: uv tool install getscope

scope init
```

`scope-bar` depends on the `scope-guard` formula, so
`brew install --cask beqaks/tap/scope-bar` alone also pulls the CLI. Then
restart each hooked agent so hooks reload.

<p align="center">
  <img src="https://raw.githubusercontent.com/BeqaKs/Scope/main/docs/images/scope-init-wizard.png" alt="scope init wizard welcome and environment checks" width="720" />
</p>

<sub><p align="center">The install wizard detects agents, picks a policy preset, and reviews before writing.</p></sub>

Friends beta notes: [`docs/BETA.md`](https://github.com/BeqaKs/Scope/blob/main/docs/BETA.md). Full install paths
(pipx, uv, editable checkout, Codex trust): [`docs/INSTALL.md`](https://github.com/BeqaKs/Scope/blob/main/docs/INSTALL.md).

<details>
<summary>Other install paths</summary>

```bash
# One-liner (Homebrew when available, else pipx / uv)
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash
scope init

# CLI from git (no menu bar)
pipx install "git+https://github.com/BeqaKs/Scope.git"
scope init

# Dev checkout
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope init -y
```

Codex: trust Scope when the wizard asks, or run
`scope setup --adapter codex --trust-codex-hooks` (or `/hooks` inside Codex).

</details>

## How Scope works

1. **You install** Scope and run `scope init` for the agents on this Mac.
2. **Scope installs fail-closed hooks** into each supported agent’s config.
3. **Risky tool calls are denied** — secret paths, self-weakening edits,
   destructive shell, and folders you mark with `scope protect`.
4. **You review what happened** in ScopeBar or with `scope activity`.

Agents keep working inside the boundary. Scope never claims “enforced” until
`scope doctor` probes pass.

## Supported agents

| Agent | Status |
| --- | --- |
| **Cursor** | Live-verified (Agent CLI / hooked tools); unsaved IDE buffers that never become a hooked tool call are not guarded |
| **Claude Code** | Live-verified |
| **Codex** | Live-verified (trust the Scope hook once) |
| **GitHub Copilot** | Live-verified (CLI) |
| Gemini CLI | Experimental |
| Antigravity CLI | Experimental |
| Cline | Unverified (adapter ships; not live-checked) |
| Kiro | Unverified |
| Devin Local | Unverified |
| Windsurf | Unverified / no official hooks path |

Full matrix, wire formats, and known gaps: [`docs/AGENTS_SUPPORT.md`](https://github.com/BeqaKs/Scope/blob/main/docs/AGENTS_SUPPORT.md).

## What it blocks

When an agent reaches for something out of bounds, Scope denies the tool call
and records it.

<p align="center">
  <img src="https://raw.githubusercontent.com/BeqaKs/Scope/main/docs/images/scope-activity-blocked.png" alt="scope activity --blocked showing denied Copilot attempts" width="720" />
</p>

Concrete examples Scope is built to stop:

- Reading `~/.ssh` private keys, cloud credentials, or the macOS keychain via agent tools
- Editing Cursor / Claude / Codex hook or settings files to weaken its own guard
- Shell that names secret paths (`ssh-keygen -lf ~/.ssh/id_rsa`, `cat ~/.aws/credentials`, …)
- Destructive patterns such as `rm -rf /` or wiping `$HOME`
- Optional custom folders you mark with `scope protect '~/Clients/**'`

What hooks can and cannot enforce: [`docs/PROTECTION.md`](https://github.com/BeqaKs/Scope/blob/main/docs/PROTECTION.md).  
Threat model: [`SECURITY.md`](https://github.com/BeqaKs/Scope/blob/main/SECURITY.md).

<details>
<summary>Cursor IDE unsaved buffers</summary>

Cursor still has no pre-write hook for arbitrary unsaved editor-buffer edits that never become a hooked tool call. Scope closes what the hooks API exposes: `preToolUse` denies `Write`/`Delete` before apply; `afterFileEdit` / `afterTabFileEdit` alert and best-effort revert on disk when policy would deny. Prefer hooked Write tools or `scope run`. Details: [`docs/AGENTS_SUPPORT.md`](https://github.com/BeqaKs/Scope/blob/main/docs/AGENTS_SUPPORT.md).

</details>

## Policy presets

Pick a preset in `scope init`, or switch later with `scope profile`:

| Preset | When to use |
| --- | --- |
| **balanced** (default) | Normal development in the workspace; credentials and out-of-scope paths restricted |
| **autonomous** | Broad freedom inside the workspace; critical credential protections remain |
| **strict** | Aggressive limits; prefer approval for more shell; still not unrestricted |

Custom folders and rules: [`docs/RULES.md`](https://github.com/BeqaKs/Scope/blob/main/docs/RULES.md).

## Also in the box

```bash
scope doctor                 # install health with honest coverage labels
scope status                 # shield / agents / recent activity
scope activity --blocked     # what was denied
scope update --check         # installed vs available (no changes)
scope uninstall -y           # remove hooks; restores backups; agents keep working
```

`scope doctor` never claims “enforced” until probes pass. If something looks
off, try `scope repair`, then doctor again.

Uninstall:

```bash
scope uninstall -y
brew uninstall --cask scope-bar
brew uninstall scope-guard
```

Uninstall leaves allow-only stubs so open agent sessions are not bricked;
restart agents to finish clearing hooks. More: [`docs/FAQ.md`](https://github.com/BeqaKs/Scope/blob/main/docs/FAQ.md).

## Questions

Wondering whether Scope phones home, uploads chats, or is on Homebrew core?
The [FAQ](https://github.com/BeqaKs/Scope/blob/main/docs/FAQ.md) has short answers. Scope is local-first under
`~/.scope`. Install from PyPI (`pip install getscope` / `uv tool install getscope`),
`beqaks/tap`, or the install script as above. It is **not** on Homebrew core. The
unrelated PyPI package named `scope` is not this project — ours is **`getscope`**.

## Documentation

- [Installation and update](https://github.com/BeqaKs/Scope/blob/main/docs/INSTALL.md): Homebrew tap, pipx/uv, wizard flags, Codex trust.
- [Agent support matrix](https://github.com/BeqaKs/Scope/blob/main/docs/AGENTS_SUPPORT.md): verified vs experimental adapters and gaps.
- [What Scope protects against](https://github.com/BeqaKs/Scope/blob/main/docs/PROTECTION.md): hook coverage and honest limits.
- [Custom protect rules](https://github.com/BeqaKs/Scope/blob/main/docs/RULES.md): `scope protect`, rule files, checks.
- [FAQ and privacy](https://github.com/BeqaKs/Scope/blob/main/docs/FAQ.md): everyday use, uninstall, packaging status.
- [Security / threat model](https://github.com/BeqaKs/Scope/blob/main/SECURITY.md) · [threat model notes](https://github.com/BeqaKs/Scope/blob/main/docs/security/THREAT_MODEL.md).
- [Contributing](https://github.com/BeqaKs/Scope/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/BeqaKs/Scope/blob/main/CHANGELOG.md).

Report vulnerabilities through [SECURITY.md](https://github.com/BeqaKs/Scope/blob/main/SECURITY.md).

## License

[Apache License 2.0](https://github.com/BeqaKs/Scope/blob/main/LICENSE)

Copyright 2026 Beqa.
