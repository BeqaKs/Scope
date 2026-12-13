# Scope Guard

**Autonomy, within boundaries.**

Scope Guard is a **local** security companion for AI coding agents. It installs
fail-closed hooks so agents cannot quietly read secrets, rewrite their own
permissions, or run destructive shell without a deny.

CLI: **`scope`** · Package: **`scope-guard`** · Mascot: **Scope** (a knight looking through a scope)

## Install

**Recommended (once the Homebrew tap is public):**

```bash
brew install --cask beqaks/tap/scope-bar
scope init
```

CLI-only: `brew install beqaks/tap/scope-guard` then `scope init`.

**Curl one-liner (works after this repo is public):**

```bash
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash
scope init
```

While the repo is private, `raw.githubusercontent.com` returns 404 without auth —
use a local checkout, or `pipx install "git+https://github.com/BeqaKs/Scope.git"`
with git credentials. Full paths: [`docs/INSTALL.md`](docs/INSTALL.md).

Then restart Cursor / Claude Code / Codex so hooks reload. For Codex, trust the
Scope guard when prompted, or run
`scope setup --adapter codex --trust-codex-hooks` (or `/hooks` inside Codex).

Dev checkout: `uv venv && source .venv/bin/activate && uv pip install -e ".[dev]" && scope init -y`

## What it protects

| Surface | Examples |
| --- | --- |
| Credentials | `~/.ssh`, cloud CLIs, keychains |
| Agent config | `~/.cursor`, Claude/Codex hook & settings files, `~/.scope` |
| Shell | Sensitive paths, destructive patterns, optional OS wrap via `scope run` |
| Honesty | Labels stay `configured-unverified` until `scope verify` probes pass |

### Verified integrations

Live-verified on hooked tool calls: **Cursor Agent CLI**, **Claude Code**, and
**Codex** (Codex also needs hook trust). GitHub Copilot CLI is also
live-verified. Details: [`docs/AGENTS_SUPPORT.md`](docs/AGENTS_SUPPORT.md).

### Experimental / untested

Adapters ship for **Gemini CLI**, **Cline**, **Kiro**, and **Devin Local**, but
they are **not** live-verified on a host with those agents installed. Treat them
as experimental until `scope verify` / a live session says otherwise.

### Known limitation — Cursor IDE editor buffers

Cursor still has **no pre-write hook for arbitrary unsaved IDE / editor-buffer
edits** that never become a hooked tool call. Scope closes what the hooks API
exposes:

| Hook | What Scope does |
| --- | --- |
| `preToolUse` (`Write`/`Delete`) | **Deny before apply** (path + content scan) |
| `afterFileEdit` / `afterTabFileEdit` | Inspect `edits[{old_string,new_string}]`; **alert + best-effort on-disk revert** when policy would deny (Cursor cannot block these post-edit hooks) |
| `beforeShellExecution` / `beforeReadFile` / `beforeMCPExecution` | Unchanged allow/deny gates |

Remaining gap: buffer-only edits that never fire `preToolUse` / `afterFileEdit`
are still **not guarded**. Prefer agent Write tools (hooked) or `scope run`.
Re-run `scope setup --adapter cursor` (or repair) so `hooks.json` gains the new
events.

Threat model: [`SECURITY.md`](SECURITY.md) ·
[`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md) ·
redteam scorecard: [`docs/redteam-scorecard.md`](docs/redteam-scorecard.md)

## Everyday commands

```bash
scope status                 # shield / agents / recent activity
scope doctor                 # install health
scope update                 # brew upgrade + refresh hooks (or print the one-liner)
scope update --check         # installed vs available; change nothing
scope activity --min-severity medium
scope watch                  # live TUI (pip install 'scope-guard[watch]')
scope protect '~/Clients/**' --name 'Client files'   # custom block rules
scope rules                  # list built-in + global + repo rules
scope uninstall -y           # remove hooks (leaves allow stubs so agents keep working)
```

Custom folders: [`docs/RULES.md`](docs/RULES.md) (`~/.scope/rules.toml` + repo `.scope.toml`).

## Screenshots

**TODO — real Terminal / ScopeBar captures before public launch.**

Until then, do not treat the design renders under
[`docs/design/cli/real/`](docs/design/cli/real/) as product screenshots — they are
SVG/PNG mock composites from the CLI renderers (fake `$HOME`), not Mac Terminal
recordings. Watch placeholder:
[`docs/images/scope-watch-placeholder.md`](docs/images/scope-watch-placeholder.md).

Text-style CLI sample (headless, fake HOME):

```text
# TODO: replace with asciinema / script(1) capture of:
#   scope status && scope doctor
$ scope --version
scope-guard 1.0.0rc4
```

## macOS menu bar (ScopeBar)

Build on a Mac (not this Linux worker):

```bash
bash macos/build.sh && bash macos/run.sh
```

See [`macos/README.md`](macos/README.md). Preferred install once public:
`brew install --cask beqaks/tap/scope-bar`.

## Docs & contributing

[`docs/INSTALL.md`](docs/INSTALL.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) ·
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) · [`SECURITY.md`](SECURITY.md) ·
[`CHANGELOG.md`](CHANGELOG.md) · [`docs/DECISIONS.md`](docs/DECISIONS.md)

Private beta notes (friends): [`docs/BETA.md`](docs/BETA.md).

## License

Scope Guard is licensed under the [Apache License 2.0](LICENSE).
Copyright 2026 Beqa Ksovreli.
