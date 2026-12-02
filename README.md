# Scope

**Autonomy, within boundaries.**

Local-first security companion for AI coding agents (Cursor, Claude Code, Codex).  
The mascot is **Scope** — a knight looking through a scope. Apache 2.0.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash
scope init
```

(`pipx install "git+https://github.com/BeqaKs/Scope.git"` works today. Homebrew: `brew install beqaks/scope/scope` after the tap is published — see [`docs/INSTALL.md`](docs/INSTALL.md).)

## Quick start (dev checkout)

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope init -y               # detect agents, install hooks, doctor
scope status
scope activity --min-severity medium
scope uninstall --adapter all
```

Legacy non-interactive: `scope setup --adapter cursor|claude-code|codex|all`.

## Docs

[`docs/INSTALL.md`](docs/INSTALL.md) · [`docs/SEVERITY.md`](docs/SEVERITY.md) · [`docs/ROADMAP.md`](docs/ROADMAP.md) · [`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md) · [`docs/DECISIONS.md`](docs/DECISIONS.md)

## Tests

```bash
pytest tests/test_severity.py tests/test_install_init.py -q
# macOS fake HOME:
bash scripts/scenarios_macos.sh
```

Automated tests use fake HOME only — never real `~/.cursor` / `~/.claude` / `~/.codex`.
