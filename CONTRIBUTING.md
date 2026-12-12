# Contributing to Scope Guard

Please read [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md). By participating, you
agree to uphold it. Security issues go through [`SECURITY.md`](SECURITY.md) —
never open a public issue for an unfixed critical bypass.

## Ground rules

- Never touch real `~/.cursor`, `~/.claude`, `~/.codex`, or `~/.scope` when testing.
  Use pytest’s fake HOME fixtures (see `tests/conftest.py`, `tests/scenarios/`).
- Do not publish tags, GitHub Releases, the public Homebrew tap, or PyPI from agents.
- Do not force-push. Stage explicit paths (`git add path…`), never `git add -A`.
- No Swift / ScopeBar builds on the Linux worker — note Mac follow-ups instead.
- Record product decisions in [`docs/DECISIONS.md`](docs/DECISIONS.md) (`D###`).
- Do not commit personal emails, phone numbers, absolute home paths, Apple Team
  IDs, keychain profile names, or tokens.

## Setup

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

## Tests & lint

```bash
# Targeted (preferred while iterating)
python -m pytest tests/scenarios/launch/ tests/test_phase25_adapters.py -q

# Full suite (linux on lab runner; macos + ScopeBar on Mac runner when heavy)
python -m pytest -q

# Lint (ruff — D059)
ruff check src tests
ruff format --check src tests
```

CI: [`.github/workflows/test.yml`](.github/workflows/test.yml) — fork PRs use
`ubuntu-latest`; same-repo PRs use self-hosted Linux (`scope-ci`). Self-hosted
Mac (`scope-ci-mac`) runs only on `push` to `main` or `workflow_dispatch` —
never on PRs. Docs-only changes skip CI. Policy:
[`docs/RELEASING.md`](docs/RELEASING.md) § CI policy.

## Scenarios

Adversarial / lifecycle matrix: [`docs/testing/SCENARIOS.md`](docs/testing/SCENARIOS.md).

## Pull requests

- Branch name: `cursor/<short-description>-e7d1` (or your team’s prefix).
- Prefer small PRs: behavior change + tests + decision note when non-obvious.
- Use the PR template. Link related docs (`AGENTS_SUPPORT`, threat model) when relevant.

## Agent adapters

Shipped adapters live under `src/scope/adapters/{cursor,claude_code,codex}/`
and register in `adapters/registry.py`. New agents: see
[`docs/AGENTS_SUPPORT.md`](docs/AGENTS_SUPPORT.md) — only wire where an official
pre-tool hook exists; cite the vendor doc URL.

## License

By contributing, you agree that your contributions are licensed under the
[Apache License 2.0](LICENSE) (copyright holder: Beqa Ksovreli).
