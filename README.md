# Scope Guard

**Autonomy, within boundaries.**

Local-first security companion for AI coding agents (Cursor, Claude Code, Codex).  
Product / dist name: **Scope Guard** (`scope-guard`). CLI: **`scope`**.  
The mascot is **Scope** — a knight looking through a scope. Apache 2.0.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash
scope init
```

(`pipx install "git+https://github.com/BeqaKs/Scope.git"` works today. Homebrew: `brew install beqaks/tap/scope-guard` after the tap ships — see [`docs/INSTALL.md`](docs/INSTALL.md). Current version: `1.0.0rc1`.)

## Quick start (dev checkout)

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope init -y               # detect agents, install hooks, doctor
scope status
scope activity --min-severity medium
scope watch                 # live TUI (needs textual; included in .[dev] / [watch])
scope uninstall --adapter all
```

Legacy non-interactive: `scope setup --adapter cursor|claude-code|codex|all`.

## Watch

```bash
pip install 'scope-guard[watch]'   # if not already
scope watch
```

Keys: `q` quit · `f` adapter · `s` severity · `r` rule · `/` search · `p` pause · Enter detail · `c` clear view · `?` help.

**Screenshot placeholder:** `docs/images/scope-watch.png` (Mac capture after 6b review — see [`docs/images/scope-watch-placeholder.md`](docs/images/scope-watch-placeholder.md)).

## macOS menu bar (Phase 6d)

Build on a Mac (not the homelab):

```bash
bash macos/build.sh
bash macos/run.sh
cd macos/ScopeBar && swift test
```

See [`macos/README.md`](macos/README.md).

## Docs

[`docs/INSTALL.md`](docs/INSTALL.md) · [`docs/SEVERITY.md`](docs/SEVERITY.md) · [`docs/ROADMAP.md`](docs/ROADMAP.md) · [`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md) · [`docs/DECISIONS.md`](docs/DECISIONS.md)

## Tests

```bash
pytest tests/test_severity.py tests/test_install_init.py tests/test_cli_version.py tests/test_watch.py -q
# macOS fake HOME:
bash scripts/scenarios_macos.sh
```

Automated tests use fake HOME only — never real `~/.cursor` / `~/.claude` / `~/.codex`.
