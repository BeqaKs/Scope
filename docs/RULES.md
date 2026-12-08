# Scope — Custom protect rules

Add folders and files that agents must not touch (or should only warn about),
beyond the built-in credential and agent-config trees.

## Files

| File | Scope | Notes |
| --- | --- | --- |
| `~/.scope/rules.toml` | Per-user (global) | Written by `scope protect`; owner-read-only (`0444`) after each rewrite |
| `<workspace>/.scope.toml` | Per-repo (team-shared) | Commit to git; can only **add** protection, never weaken global/built-in |

Invalid TOML or schema → that file’s rules are **ignored** (fail closed for the
file) and `scope doctor` shows a readable **FAILED** `custom_rules` check.
Never a Python traceback.

## Schema

```toml
[[protect]]
name = "Client files"
paths = ["~/Clients/**", "~/Documents/Taxes"]
action = "block"   # or "warn"
ops = ["read", "write", "shell"]  # default: all three

# Optional — Cursor beforeMCPExecution unknown tools (D080)
[mcp]
unknown = "deny"   # or "allow" to opt out of default-deny
```

- **`name`**: short label shown in activity / `scope watch` / ScopeBar feed.
- **`paths`**: one or more path patterns. `~` / `$HOME` expand to the user home.
  Globs use `fnmatch` (`*`, `?`, `[…]`); `/**` matches that directory and children.
- **`action`**:
  - `block` — deny in hook policy; also added to Seatbelt deny list under
    `scope run` (macOS). Severity `high` (`fs.custom_protected`).
  - `warn` — allow, but log with `fs.custom_warn` at **medium** severity
    (allowed-but-risky). Not added to OS sandbox profiles.
- **`ops`**: which tool kinds the rule covers. Default is all.
- **`[mcp].unknown`**: `deny` (default) blocks Cursor `beforeMCPExecution` tool
  calls that are not routed through `scope mcp-proxy`. Set `allow` to opt out.
  Explicit `deny` in any loaded rules file wins over `allow`.

Unknown keys and bad types are rejected with a clear message.

## Precedence (additive only)

1. **Built-in** protection (`~/.ssh`, `~/.scope`, agent hook files, …) always applies.
2. **Global** `~/.scope/rules.toml` adds more paths.
3. **Repo** `.scope.toml` adds more paths on top.

Merging never removes or weakens an existing rule:

- `block` wins over `warn` for the same rule name.
- Ops are **unioned** (more ops = stronger).
- Paths are **unioned**.

## CLI

```bash
# Block a folder (global)
scope protect '~/Clients/**' --name 'Client files'

# Warn-only
scope protect '~/Downloads/inbox' --warn --name Inbox

# Team-shared rule at repo root
scope protect './secrets' --name 'Repo secrets' --repo

# List effective rules (source column: built-in / global / repo)
scope rules

# Which rule matches a path?
scope rules check '~/Clients/acme/nda.pdf'
scope rules check './secrets/key.pem' --op write

# Remove by name or path
scope unprotect 'Client files'
scope unprotect '~/Clients/**' --global
```

## What is enforced where

| Path | Hooks (Cursor / Claude / Codex / …) | `scope run` Seatbelt (macOS) | `scope run` Landlock (Linux) |
| --- | --- | --- | --- |
| Built-in trees | deny | deny | deny (HOME not allowlisted) |
| Custom **block** outside workspace | deny | deny (extra subpath) | deny (HOME not allowlisted) |
| Custom **block** inside workspace | deny | deny (extra subpath after workspace allow) | **not carve-out** — hooks only |
| Custom **warn** | allow + activity | not sandboxed | not sandboxed |
| Rewriting `rules.toml` / `.scope.toml` | deny (`fs.protected`) | deny if under `~/.scope` | deny for `~/.scope` |

## Tamper resistance (honest limits)

**Enforced**

- `~/.scope/rules.toml` is on the agent-protected write list (exact file).
- Repo `.scope.toml` writes are denied by hook policy when the resolved path
  matches the workspace rules file (or basename `.scope.toml`).
- After `scope protect` / `unprotect`, the global file is rewritten via
  temp + `rename` and restored to **0444** (same class as D065 managed hooks).
- Shell scanners also match `.scope.toml` intent tokens.

**Not enforced / residual**

- An agent that can `chmod` then rewrite (indirection / no AST) can still
  attack the global file — same residual as D065; prefer `scope run` / Seatbelt.
- Repo `.scope.toml` stays writable for humans/git (not 0444).
- Landlock cannot deny a path that sits under the allowed workspace subtree.
- Hex/`printf`/`chr()`-built paths with no sensitive substring remain a known
  hook limitation (see `docs/security/REDTEAM.md`).

## Related

- Decisions: D071 / D072 in [`DECISIONS.md`](DECISIONS.md)
- Severity: [`SEVERITY.md`](SEVERITY.md)
- Threat model: [`THREAT_MODEL.md`](THREAT_MODEL.md)
