# Agent support matrix

Decision: **D057**. Scope ships install/apply for agents with a proven hook wire.
Candidates with official pre-tool hooks are tracked here; plugin-only surfaces
stay design-only until packaging is decided.

## Shipped (install via `scope setup --adapter …`)

| Agent | Status | Mechanism | Official docs |
| --- | --- | --- | --- |
| Cursor | shipped | `hooks.json` (`beforeShellExecution`, `beforeReadFile`, `beforeMCPExecution`, …) | https://cursor.com/docs/hooks |
| Claude Code | shipped | Settings `hooks.PreToolUse` + `permissionDecision` | https://code.claude.com/docs/en/hooks |
| Codex | shipped | `hooks.json` / `config.toml` `[hooks]` (`PreToolUse`, `PermissionRequest`) | https://learn.chatgpt.com/docs/hooks |

## Documented hooks — pending Scope wire

Official file/command hooks exist. Scope **detects** home markers only; it does
**not** merge configs or install launchers yet (quality gate before shipping).

| Agent | Status | Mechanism | Official docs |
| --- | --- | --- | --- |
| Devin Local (Windsurf) | documented_pending_wire | `.devin/hooks.v1.json` `PreToolUse` | https://docs.devin.ai/cli/extensibility/hooks/overview |
| Cline | documented_pending_wire | `.clinerules/hooks/PreToolUse` / `.cline/hooks/` | https://docs.cline.bot/customization/clineignore · SDK: https://docs.cline.bot/sdk/plugins |
| Gemini CLI | documented_pending_wire | `settings.json` → `hooks.BeforeTool` | https://geminicli.com/docs/hooks/ |
| GitHub Copilot (CLI / cloud agent) | documented_pending_wire | `preToolUse` in `.github/hooks/*.json` / `~/.copilot/hooks/` | https://docs.github.com/en/copilot/reference/hooks-reference |
| Kiro | documented_pending_wire | `.kiro/hooks/*.json` `PreToolUse` / `PermissionRequest` | https://kiro.dev/docs/hooks/ |

## Design-only (plugin / in-process API)

| Agent | Status | Mechanism | Official docs |
| --- | --- | --- | --- |
| OpenClaw | design_only_plugin | `api.on("before_tool_call")` | https://docs.openclaw.ai/plugins/hooks/tool-policy |
| OpenCode | design_only_plugin | `ctx.tool.hook("execute.before")` | https://opencode.ai/docs/build/plugins/server/ |
| Amp | design_only_plugin | `amp.on("tool.call")` | https://ampcode.com/docs/customize/plugins |

## Unsupported

| Agent | Status | Why | Closest page |
| --- | --- | --- | --- |
| Roo Code | unsupported | No official hooks docs; product sunset | https://roocodeinc.github.io/Roo-Code/ |

## Related designs

- MCP proxy guard + generic `scope run <agent>`: [`docs/design/MCP_AND_AGENT_RUN.md`](design/MCP_AND_AGENT_RUN.md) (**D058**)
- Adapter registry: `src/scope/adapters/registry.py` (shipped) · `src/scope/adapters/candidates.py` (specs)
