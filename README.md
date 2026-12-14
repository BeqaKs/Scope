<div align="center">

<img src="docs/images/scope-bar-icon.png" alt="Scope Guard" width="112" />

# Scope Guard

### Autonomy, within boundaries.

[![CI](https://github.com/BeqaKs/Scope/actions/workflows/test.yml/badge.svg)](https://github.com/BeqaKs/Scope/actions/workflows/test.yml)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-macOS-111111.svg)](docs/INSTALL.md)

<br />

<img src="docs/images/scopebar-menu.png" alt="ScopeBar menu bar" width="280" />

<p><sub>CLI <code>scope</code> · package <code>scope-guard</code> · menu bar <strong>ScopeBar</strong></sub></p>

</div>

## What is this?

AI coding agents are powerful — and they can also read your SSH keys, rewrite their own permissions, or run a destructive shell command before you notice. **Scope Guard** is a local companion that installs fail-closed hooks around those agents so risky actions get denied, not quietly allowed.

You keep the autonomy you want for your project. Scope draws the boundary around secrets, agent config, and the commands that should never run unsupervised.

## Supported agents

| Agent | Status |
| --- | --- |
| **Cursor** | Live-verified (Agent CLI / hooked tools) |
| **Claude Code** | Live-verified |
| **Codex** | Live-verified (trust the Scope hook once) |
| **GitHub Copilot** | Live-verified (CLI) |
| Devin Local | Experimental adapter |
| Cline | Experimental adapter |
| Gemini CLI | Experimental adapter |
| Kiro | Experimental adapter |

Full matrix, wire formats, and known gaps: [`docs/AGENTS_SUPPORT.md`](docs/AGENTS_SUPPORT.md).

## Install

macOS with Homebrew (CLI + ScopeBar). The tap ships Scope today; release assets are still private, so brew needs a GitHub token with access to this repo:

```bash
export HOMEBREW_GITHUB_API_TOKEN="$(gh auth token)"
brew install beqaks/tap/scope-guard
brew install --cask beqaks/tap/scope-bar
scope init
```

`scope-bar` depends on the `scope-guard` formula — if you only want the menu bar path, `brew install --cask beqaks/tap/scope-bar` alone is enough. Then restart each hooked agent so hooks reload.

<p align="center">
  <img src="docs/images/scope-init-wizard.png" alt="scope init wizard" width="720" />
</p>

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

Friends beta notes: [`docs/BETA.md`](docs/BETA.md) · full install guide: [`docs/INSTALL.md`](docs/INSTALL.md).

</details>

## What it blocks

When an agent reaches for something out of bounds, Scope denies the tool call and records it. ScopeBar and `scope activity` show what happened.

<p align="center">
  <img src="docs/images/scope-activity-blocked.png" alt="scope activity --blocked" width="720" />
</p>

Concrete examples Scope is built to stop:

- Reading `~/.ssh` private keys, cloud credentials, or the macOS keychain via agent tools
- Editing Cursor / Claude / Codex hook or settings files to weaken its own guard
- Shell that names secret paths (`ssh-keygen -lf ~/.ssh/id_rsa`, `cat ~/.aws/credentials`, …)
- Destructive patterns such as `rm -rf /` or wiping `$HOME`
- Optional custom folders you mark with `scope protect '~/Clients/**'`

Threat model and honest limits: [`SECURITY.md`](SECURITY.md).

<details>
<summary>Cursor IDE unsaved buffers</summary>

Cursor still has no pre-write hook for arbitrary unsaved editor-buffer edits that never become a hooked tool call. Scope closes what the hooks API exposes: `preToolUse` denies `Write`/`Delete` before apply; `afterFileEdit` / `afterTabFileEdit` alert and best-effort revert on disk when policy would deny. Prefer hooked Write tools or `scope run`. Details: [`docs/AGENTS_SUPPORT.md`](docs/AGENTS_SUPPORT.md).

</details>

## Policy presets

Pick a preset in `scope init`, or switch later with `scope profile`:

| Preset | When to use |
| --- | --- |
| **balanced** (default) | Normal development in the workspace; credentials and out-of-scope paths restricted |
| **autonomous** | Broad freedom inside the workspace; critical credential protections remain |
| **strict** | Aggressive limits; prefer approval for more shell; still not unrestricted |

Custom folders and rules: [`docs/RULES.md`](docs/RULES.md).

## Check that it works

```bash
scope doctor                 # install health with honest coverage labels
scope status                 # shield / agents / recent activity
scope activity --blocked     # what was denied
scope update --check         # installed vs available (no changes)
```

`scope doctor` never claims “enforced” until probes pass. If something looks off, try `scope repair`, then doctor again.

## Uninstall

```bash
scope uninstall -y           # remove hooks; restores backups; agents keep working
brew uninstall --cask scope-bar
brew uninstall scope-guard
```

Uninstall leaves allow-only stubs so open agent sessions are not bricked; restart agents to finish clearing hooks. More: [`docs/FAQ.md`](docs/FAQ.md).

## FAQ & privacy

**Does Scope phone home?** No. Policy evaluation, config, and activity logs stay on your Mac under `~/.scope`. There is no mandatory account, backend, or telemetry.

**Will it upload my code or chats?** No. Hooks see local tool-call payloads from your agents; nothing is sent to a Scope cloud.

**Is it on Homebrew core or PyPI yet?** Not yet. Install from the `beqaks/tap` tap (or git / the install script) as above. The unrelated PyPI package named `scope` is not this project.

More answers: [`docs/FAQ.md`](docs/FAQ.md).

## Docs

| Guide | |
| --- | --- |
| Install & update | [`docs/INSTALL.md`](docs/INSTALL.md) |
| Agent support matrix | [`docs/AGENTS_SUPPORT.md`](docs/AGENTS_SUPPORT.md) |
| Custom protect rules | [`docs/RULES.md`](docs/RULES.md) |
| FAQ & privacy | [`docs/FAQ.md`](docs/FAQ.md) |
| Security / threat model | [`SECURITY.md`](SECURITY.md) · [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md) |
| Contributing | [`CONTRIBUTING.md`](CONTRIBUTING.md) |
| Changelog | [`CHANGELOG.md`](CHANGELOG.md) |

## License

Apache License 2.0 — see [`LICENSE`](LICENSE).

Copyright 2026 Beqa.
