# Scope Guard

**Autonomy, within boundaries.**

Scope Guard is a **local** security companion for AI coding agents. It installs
fail-closed hooks so agents cannot quietly read secrets, rewrite their own
permissions, or run destructive shell without a deny.

CLI: **`scope`** · Package: **`scope-guard`** · Mascot: **Scope** (a knight looking through a scope)

## Install (one command)

```bash
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash && scope init
```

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

Shipped agents: **Cursor**, **Claude Code**, **Codex**, plus Gemini / Copilot / others.  
Support matrix: [`docs/AGENTS_SUPPORT.md`](docs/AGENTS_SUPPORT.md) · Threat model: [`SECURITY.md`](SECURITY.md) · [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md) · Redteam scorecard: [`docs/redteam-scorecard.md`](docs/redteam-scorecard.md)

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

Design renders (placeholders until Mac captures land):

| | |
| --- | --- |
| Status | ![status](docs/design/cli/real/status_protected_120.png) |
| Doctor | ![doctor](docs/design/cli/real/doctor_120.png) |
| Activity | ![activity](docs/design/cli/real/activity_120.png) |
| Watch | see [`docs/images/scope-watch-placeholder.md`](docs/images/scope-watch-placeholder.md) |

More: [`docs/design/cli/real/`](docs/design/cli/real/)

## macOS menu bar (ScopeBar)

Build on a Mac (not this Linux worker):

```bash
bash macos/build.sh && bash macos/run.sh
```

See [`macos/README.md`](macos/README.md).

## Docs & contributing

[`docs/BETA.md`](docs/BETA.md) (private beta for friends) · [`docs/INSTALL.md`](docs/INSTALL.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`SECURITY.md`](SECURITY.md) · [`CHANGELOG.md`](CHANGELOG.md) · [`docs/DECISIONS.md`](docs/DECISIONS.md)

## License

Scope Guard is licensed under the [Apache License 2.0](LICENSE).
Copyright 2026 Beqa Ksovreli.
