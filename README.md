# Scope

**Autonomy, within boundaries.**

Local-first security companion for AI coding agents (Cursor, Claude Code, Codex).  
License: Apache 2.0 · Status: **Phase 0** (research + PoC — awaiting review)

## Phase 0

Docs (start here):

| Doc | Purpose |
| --- | --- |
| [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) | Product definition |
| [docs/RESEARCH.md](docs/RESEARCH.md) | Agent + OS research (cited) |
| [docs/COMPETITORS.md](docs/COMPETITORS.md) | Promptfoo, Garak, Adrian, Pipelock, … |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | Trust assumptions & bypasses |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Proposed architecture + first integration |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | Agent / hook / OS coverage matrix |
| [docs/DECISIONS.md](docs/DECISIONS.md) | ADRs |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased roadmap |
| [docs/PHASE1_PLAN.md](docs/PHASE1_PLAN.md) | Detailed Phase 1 plan (not started) |

## Proof of concept

See [poc/README.md](poc/README.md).

### On a Mac (Beqa)

```bash
scripts/poc_macos.sh
```

macOS Seatbelt results are **NOT YET VERIFIED ON macOS** until that command is run locally.

### On Linux

```bash
scripts/poc_linux.sh
```

Uses **Landlock** OS enforcement (verified on the Phase 0 lab host).

### Tests (targeted)

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
pytest tests/test_poc_linux.py tests/test_hook.py tests/test_redact.py tests/test_poc_macos.py
```

macOS-only tests skip on Linux with an explicit reason.

## Principles

- No mandatory cloud
- Never claim enforcement without a verification probe
- Distinguish agent permissions, hooks, and OS sandboxing
