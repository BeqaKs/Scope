# Scope — Architecture (Phase 0 proposal)

Status: **proposal for review**. Not implemented beyond `poc/`.

## 1. Recommended architecture

```text
                 ┌─────────────────────────────────────────┐
                 │                 CLI (Typer)             │
                 │  setup | status | profile | verify | …  │
                 └───────────────┬─────────────────────────┘
                                 │
                 ┌───────────────▼─────────────────────────┐
                 │              Core engine                 │
                 │  profiles → policy decisions (deterministic) │
                 │  risk labels · coverage status enums     │
                 └───────┬─────────────────┬───────────────┘
         ┌───────────────┼─────────────────┼───────────────┐
         ▼               ▼                 ▼               ▼
   Agent adapters   Enforcement      Activity         Verification
   Cursor / …       OS + hooks       JSONL+redact     safe probes
```

### Layers (must stay distinct)

1. **Agent-level permissions** — provider allow/ask/deny, `permissions.json`, Claude rules, Codex approvals  
2. **Hooks** — Scope scripts that observe/block tool calls the agent framework exposes  
3. **OS enforcement** — Seatbelt (macOS), Landlock (Linux PoC), or provider sandbox backends  

A decision object always records which layer(s) applied.

### Core packages (future `src/scope/`)

| Package | Responsibility |
| --- | --- |
| `core` | Policy model, decision engine, enums (`enforced_verified`, …) |
| `adapters.*` | Read/backup/apply/rollback per agent; never silent overwrite |
| `enforcement` | Platform backends; no provider JSON knowledge |
| `activity` | Append-only JSONL, redaction |
| `verification` | Safe fixtures, probes, reports |
| `config` | Profiles Balanced / Autonomous / Strict |
| `cli` | User-facing commands |

### Non-goals for architecture

- No PostgreSQL / FastAPI / Compose control plane
- No cloud backend in MVP
- No LLM in the authorize path

## 2. Data flow (runtime)

1. User selects profile → Core expands to provider settings + OS template + hook policy  
2. Adapter backs up existing files → writes hooks / sandbox / permissions deltas  
3. Agent runs tool → hook may deny/ask (layer 2)  
4. If shell is sandboxed, OS denies path/network (layer 3)  
5. Activity records observed decision with redaction  
6. `scope verify` replays safe probes and prints coverage matrix

## 3. Recommended first integration: **Cursor**

### Why Cursor first

1. **MVP says one integration**; Beqa’s primary environment is Cursor.  
2. Cursor exposes a **complete control surface** Scope can coordinate: hooks, `sandbox.json`, `permissions.json`, run modes — today fragmented for normal developers.  
3. Phase 0 PoC already mirrors Cursor hook JSON (`allow`/`deny`) plus OS enforcement, so Phase 1 can install a real hook without inventing a new agent protocol.  
4. Claude Code and Codex already have strong native sandboxes; Scope still helps, but **config coordination + verification** is the sharpest immediate wedge on Cursor.  
5. Roadmap Phase 4 already reserves Claude Code + Codex adapters after the foundation lands.

### Why not Claude Code or Codex first

- **Claude Code:** Excellent Bash sandbox docs, but file tools/MCP sit outside that sandbox; adapter must teach a more subtle coverage story before CLI “setup success” is honest. Better as second adapter once status UX exists.  
- **Codex:** OS sandbox is mature; less “missing product” to wrap in Phase 1, more “detect and verify”. Still high value in Phase 4 standardization.

### Cursor adapter Phase 1 scope (preview)

- Detect `~/.cursor` / project `.cursor`  
- Backup `hooks.json`, `sandbox.json`, `permissions.json`  
- Apply Balanced profile defaults (credential path denies via hooks + sandbox path hints)  
- `status` / `rollback` / `uninstall`  
- Does **not** yet claim full OS wrapping of the Cursor app process — shell sandbox + hooks only, with explicit labels

## 4. Enforcement backend plan

| Platform | MVP backend | Fallback |
| --- | --- | --- |
| macOS | Seatbelt profile via `sandbox-exec` for verification probes and, later, documented wrap helpers | Provider sandbox; ES research track |
| Linux | Landlock for Scope probes / optional wrap; bwrap when AppArmor permits | Mark Unsupported if neither works |
| Windows | Unsupported in early phases | Follow Codex/Claude WSL guidance |

## 5. PoC mapping

The Phase 0 `poc/` package is a vertical slice:

- Hook detector (layer 2 simulation)
- Landlock (Linux) / Seatbelt (macOS) runner (layer 3)
- JSONL + redaction
- Pytest on Linux; macOS tests skipped with reason

It deliberately does **not** create the full `src/scope` tree yet.
