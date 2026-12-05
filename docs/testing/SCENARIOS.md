# Scope — Launch scenario matrix (Phase 2)

Decision: **D055**. All automated cases run under a **fake HOME** only — never
real `~/.cursor`, `~/.claude`, `~/.codex`, or `~/.scope`.

## Axes

| Axis | Values |
| --- | --- |
| **Agent** | Cursor · Claude Code · Codex |
| **Install method** | `brew_opt` (Homebrew `$PREFIX/opt/…` python) · `uv_tool` / `cli_venv` (tool venv stamp) · `source` (`~/.scope/runtime` from checkout) |
| **Lifecycle** | fresh install · upgrade (re-setup) · reinstall · uninstall · uninstall while hooks still registered · interpreter moved/missing |
| **Failure** | from [`docs/security/THREAT_MODEL.md`](../security/THREAT_MODEL.md): missing Python, timeout, crash, bad payload, corrupt config, `~/.scope` missing, tamper |

## Coverage map → tests

| Scenario id | What | Test module |
| --- | --- | --- |
| `life.*.fresh` | setup each agent into empty fake HOME | `tests/scenarios/launch/test_lifecycle_matrix.py` |
| `life.*.upgrade` | setup twice / repair | same |
| `life.*.uninstall` | uninstall leaves allow stubs / cleared state | same + `test_uninstall_cursor_stubs.py` |
| `life.*.python_missing` | launcher allow + high alert | `test_hardening_runner.py` / launch e2e |
| `install.brew_opt` | Cellar→opt rewrite | `tests/test_homebrew_opt_python.py` |
| `install.cli_venv` | cli_venv stamp path | `tests/scenarios/launch/test_install_methods.py` |
| `install.source` | source runtime stamp | same |
| `bypass.edit_hooks` | Write/Edit/shell against Scope hooks & agent configs | `tests/scenarios/launch/test_bypass_attempts.py` |
| `bypass.redirect_sed_python` | shell redirection / sed / `python -c` | same |
| `bypass.symlink_traversal` | symlink + `..` / case tricks | same |
| `bypass.env_override` | `SCOPE_HOME` / profile env tricks | same |
| `fuzz.payload` | malformed / oversized / wrong-type stdin | `tests/scenarios/launch/test_malformed_payloads.py` |
| `e2e.launcher` | real `run_*_guard` shim → policy allow/deny | `tests/scenarios/launch/test_e2e_launcher.py` |

## CI

GitHub Actions [`.github/workflows/test.yml`](../../.github/workflows/test.yml)
runs Linux pytest on the homelab self-hosted runner (`self-hosted`, `linux`,
`scope-ci`; system `python3` + fresh venv). When heavy paths change (or on
`push`/`workflow_dispatch`), macOS jobs run on Beqa’s Mac runner
(`self-hosted`, `macOS`, `scope-ci-mac`): ScopeBar (`macos/build.sh` +
`swift test`) and pytest under an isolated `${{ runner.temp }}` HOME. See
D074 / D075. Fork PRs are skipped.

## Manual / Mac-only (not automated here)

- Live Cursor / Claude Code / Codex sessions with trusted hooks
- ScopeBar notification for `hook.python_missing` (stored `severity=high` already works; optional Swift classifier mirror)
- Real Homebrew reinstall on Beqa’s Mac
