# Scope

**Autonomy, within boundaries.**

Local-first security companion for AI coding agents (Cursor first).  
License: Apache 2.0 · Status: **Phase 3** (activity & verification — awaiting Mac review)

## Quick start

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope setup                 # Balanced; backs up ~/.cursor first
scope status                # honest agent / hook / OS labels
scope doctor                # install / hook / verify / hardlink checks
scope verify                # default OS scenario (temp fixture)
scope verify --list
scope verify --scenario fs_core
scope activity --blocked    # redacted JSONL history
scope report                # Markdown+JSON under ~/.scope/reports/
scope run -w . -- pytest -q
scope rollback
```

Optional shell wrap (D017):

```bash
scope setup --wrap-shell    # hook may rewrite allows via updatedCommand → scope run
scope verify                # includes wrap_shell_rewriter_active probe
```

## Phase 3 in one line

Activity history + doctor + named verify scenarios + reports + opt-in `scope run` shell wrap, all with scenario tests and probe-gated honesty.

## Docs

See `docs/` — especially `PHASE3_PLAN.md`, `COMPATIBILITY.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `ROADMAP.md`.

## Tests

```bash
pytest tests/scenarios tests/test_phase1_cli.py tests/test_phase2_os.py \
  tests/test_hardlinks.py tests/test_policy.py tests/test_cursor_guard.py \
  tests/test_redact.py -q
# macOS (fake HOME only):
bash scripts/scenarios_macos.sh
```

Uses fake HOME / temp fixtures only — never real `~/.cursor` or real credentials in automated tests.
