# Security policy

## Reporting a vulnerability

Email the maintainer privately (GitHub profile for **BeqaKs**) with:

- Scope Guard version (`scope --version`)
- Agent(s) affected (Cursor / Claude Code / Codex / other)
- Reproduction under a **fake HOME** when possible
- Impact (secret read, hook bypass, privilege escalation, DoS)

Please do **not** open a public issue for unfixed critical bypasses.

## What Scope claims (and does not)

Scope installs fail-closed hooks and optional OS wrap (`scope run`). It does
**not** claim to constrain:

- Provider bugs that skip hooks
- MCP traffic that never passes through Scope’s optional proxy
- The IDE/GUI process itself (only wrapped commands / hook-visible tools)

See [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md).

## Supported versions

| Version | Support |
| --- | --- |
| `1.0.0rc1` (main) | Active — pre-release |
| Older local builds | Best-effort |

## Hardening notes for contributors

- Hook launchers must stay durable (Homebrew **opt** python, not Cellar).
- Missing Python / missing `~/.scope` → **allow** + loud alert (anti-brick).
- Bad/unknown payload, crash, timeout → **deny**.
- Keep `~/.scope` dirs `0700` / files `0600`.
