# MCP proxy guard + `scope run <agent>` (Phase 2.5 design)

Decision: **D058**. Full production build is a later phase. This note locks the
shape; a minimal prototype lives behind env flags.

## Why hooks are not enough

Hooks see the tool calls the host agent chooses to expose. MCP stdio helpers,
alternate CLIs, and provider bugs that skip hooks remain outside that path
(see [`docs/security/THREAT_MODEL.md`](../security/THREAT_MODEL.md) §5).

## MCP proxy guard

**Goal:** sit in front of an MCP server (stdio first; HTTP later) and run the
same Scope policy engine before `tools/call`.

```
agent ──JSON-RPC──▶ scope mcp-proxy ──▶ real MCP server
                         │
                         └─ policy.decide(Action) → allow / deny
```

**Prototype (flag):** `SCOPE_MCP_PROXY=1` enables `python -m scope.mcp_proxy`
as a stdio relay. Deny responses return JSON-RPC errors; allow passes through.
Not registered as a default install path.

**Non-goals for the prototype:** OAuth MCP, remote HTTP, rewriting tool schemas,
or claiming coverage for MCP traffic that bypasses the proxy.

## Generic `scope run <agent>`

Today `scope run -w <workspace> -- <cmd>` OS-sandboxes an arbitrary command
(Seatbelt / Landlock). Phase 2.5 extends the UX:

```
scope run --agent cursor|claude-code|codex [-w <workspace>] [--] <cmd…>
```

With `--agent`, Scope sets `SCOPE_ADAPTER` / integrity context before the
sandbox exec so activity logs attribute correctly. Optional
`SCOPE_AGENT_LAUNCH=1` may resolve a known CLI binary (`cursor-agent`,
`claude`, `codex`) when `<cmd>` is omitted — still experimental.

**Non-goals:** replacing provider sandboxes, wrapping the IDE GUI process, or
force-installing agents.

## Rollout

1. Prototype behind flags (this PR).
2. Fake-HOME tests for deny/allow on a toy MCP `tools/call`.
3. Later: install helpers, doctor checks, ScopeBar surfacing.
