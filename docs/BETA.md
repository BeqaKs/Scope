# Scope private beta (friends)

Short guide for trying Scope while the repo and Homebrew tap are still private.
Facts here match the rest of this repo — see also [`INSTALL.md`](INSTALL.md),
[`RULES.md`](RULES.md), and [`AGENTS_SUPPORT.md`](AGENTS_SUPPORT.md).

## What Scope is

Scope Guard is a **local** security companion for AI coding agents. Verified
hooks today: **Cursor Agent CLI**, **Claude Code**, **Codex**, and **Copilot
CLI**. Gemini CLI / Cline / Kiro / Devin Local ship as experimental adapters
only. It installs fail-closed hooks so agents cannot quietly read secrets,
rewrite their own permissions, or hit sensitive paths without a deny.

The menu bar app is **ScopeBar** — same product, with the pixel-art knight
looking through a scope. CLI command: **`scope`**. Package: **`scope-guard`**.

## Requirements

- **macOS 13+** (Ventura) — ScopeBar’s cask declares `depends_on macos: :ventura`
- **Homebrew**
- **GitHub CLI (`gh`)** logged in — needed for the private tap / release assets

## Install (repo still private)

1. Ask Beqa to add you as a collaborator on **`BeqaKs/Scope`** and
   **`BeqaKs/homebrew-tap`**.
2. Log in with `gh` if you have not already (`gh auth login`).
3. Install:

```bash
export HOMEBREW_GITHUB_API_TOKEN="$(gh auth token)"
brew tap beqaks/tap
brew install --cask beqaks/tap/scope-bar
scope init
scope doctor
```

The cask pulls formula `scope-guard` (the CLI), then installs ScopeBar.app.

CLI-only alternative: `brew install beqaks/tap/scope-guard`.

Once the repos are public, the token / collaborator steps go away and you can
use a plain `brew install --cask beqaks/tap/scope-bar` (see
[`INSTALL.md`](INSTALL.md)).

## First run

- **Restart** each agent you just hooked (Cursor, Claude Code, Codex, …) so
  hooks reload.
- **Codex:** trust the Scope hook once — answer yes at the init trust prompt,
  run `scope setup --adapter codex --trust-codex-hooks`, or inside Codex run
  `/hooks`, select **Scope guard**, confirm `run_codex_guard`, then trust.
  Until then Codex stays inactive in `scope doctor` / status.
- **macOS** may prompt for notifications (ScopeBar) or related permissions —
  allow what you are comfortable with.

`scope init` detects installed agents, backs up configs, installs hooks, and
runs doctor. Use `scope init -y` for non-interactive.

## Everyday use

| Goal | Command / app |
| --- | --- |
| Menu bar knight + feed | ScopeBar (installed with the cask; `scope init` can launch / register login) |
| Live terminal feed | `scope watch` (needs the watch extra; Homebrew formula includes it) |
| Protect a folder | `scope protect '~/Clients/**' --name 'Client files'` |
| List / check rules | `scope rules` · `scope rules check '~/Clients/acme/nda.pdf'` |
| Stay current | `scope update` (or `scope update --check`) |
| Health check | `scope doctor` · `scope status` |

Custom rules live in `~/.scope/rules.toml` (and optional repo `.scope.toml`).
Details: [`RULES.md`](RULES.md).

Keep `HOMEBREW_GITHUB_API_TOKEN` set (or stay logged into `gh`) while the tap
assets are private — `scope update` can reuse `gh auth token` for brew when the
env var is unset.

## Feedback & bugs

Useful signal while this is a private beta:

- Did init / doctor / ScopeBar make sense on first try?
- Did a hook block something it should not — or miss something it should catch?
- Any agent that failed to activate (especially Codex `/hooks` trust)?

**Report bugs** as GitHub issues on [`BeqaKs/Scope`](https://github.com/BeqaKs/Scope/issues)
(use the Beta bug template if present). Include:

- `scope --version`
- Which agent(s)
- Redacted `scope doctor` output (or `scope doctor --json`)
- Steps to reproduce

**Never paste real secrets, tokens, or private keys.** Redact paths if needed.

Security-sensitive bypasses: see [`SECURITY.md`](../SECURITY.md) (threat model,
what's covered / out of scope, private email for critical issues). Phase A
bypass coverage: [`redteam-scorecard.md`](redteam-scorecard.md) ·
[`security/REDTEAM.md`](security/REDTEAM.md).

## Uninstall

```bash
scope uninstall --adapter all --restore -y
brew uninstall --cask scope-bar
brew uninstall scope-guard
```

`scope uninstall` restores pre-install backups, asks ScopeBar to drop its login
item, and prints brew hints — it does not run `brew uninstall` itself. Restart
agents afterward so stub/hook changes reload.
