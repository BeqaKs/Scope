# Scope — Product Spec

**Codename:** Scope  
**Category:** Local AI Agent Security  
**Tagline:** "Autonomy, within boundaries."  
**Status:** Phase 0  
**Audience:** Indie and AI-assisted developers and small teams  
**Platform:** macOS first  
**Deployment:** Local-first, no mandatory cloud  
**License:** Apache 2.0  

## 1. Why

AI coding agents (Cursor, Claude Code, Codex) can read and modify files, run commands, install packages, use git, call APIs, browse the web, use MCP tools, and reach credentials. Developers grant them broad authority: auto-run modes, blanket approvals, accepting changes unreviewed.

The risks include deleting or overwriting files, reading credentials, destructive commands, exfiltration, malicious dependencies, prompt injection from repo or document content, MCP misuse, and out-of-scope operations.

The problem is not that agents are autonomous. It is that they are granted more authority than they need.

Scope is a local companion that helps developers configure, enforce, and verify boundaries. It should provide:

1. Understandable configuration
2. Runtime protection where enforceable
3. Visibility
4. Verification and testing
5. A consistent experience across agents

**Principle:** make autonomous agents safer without making them unnecessarily inconvenient. Do not force approval of every tool call.

## 2. Positioning

Scope is AI agent security focused on coding agents. It sits at the intersection of developer security tooling, runtime application security, endpoint security, and verification. It does **not** replace AV, EDR, SIEM, firewalls, or vulnerability scanners.

### Competitors (summary)

| Project | Focus | Scope difference |
| --- | --- | --- |
| **Promptfoo** | Evals, red-teaming, prompt injection / jailbreak tests, CI | Scope focuses on the execution environment and permissions, with local protection |
| **Garak** | LLM vulnerability scanner | Scope focuses on real agent capabilities, local resources, and tool execution |
| **Adrian** | Open-source agent runtime security: monitoring, tool-call inspection, blocking | Scope offers an accessible local developer experience and practical configuration |
| **Pipelock** | Open-source agent firewall: network / MCP inspection, DLP, injection detection, egress rules, audit | Scope focuses on local filesystem and execution permissions, with simple unified configuration |
| **Native features** in Cursor, Claude Code, Codex | Permissions, hooks, sandboxing, workspace limits, approvals, network controls | Scope must not duplicate them without added value; it should make them easier to configure, coordinate, and verify |

Competitor capabilities change often; Phase 0 re-examines them freshly (see `COMPETITORS.md`).

**Differentiation** is the developer experience: one local app, understandable autonomy profiles, central visibility, easy policies, native enforcement, verification that restrictions actually work, and minimal interruptions.

## 3. Users

Cursor, Claude Code, and Codex users; multi-agent users; indie hackers. They want independence and few interruptions, may not understand OS security, grant broad permissions, and prefer local software with no accounts or uploads.

**Initial use case:** an autonomous session where the agent can read and modify the project, run dev and test commands, use git, and install approved dependencies, while blocked or restricted from credential directories, unrelated files, destructive operations, unapproved external communication, and anything outside the workspace.

## 4. Requirements

### 4.1 Local-first

- No mandatory account, backend, or telemetry
- Local config, local event history, local evaluation
- No upload of code or conversations
- Any optional external service must be explicitly configured

### 4.2 Adapters

Each agent gets a separate adapter (Cursor, Claude Code, Codex) that can:

- Read config
- Install hooks
- Apply permissions
- Read events
- Restore config
- Detect conflicting settings

Never silently overwrite existing config. Back it up first and support rollback.

### 4.3 Profiles

- **Balanced** (default): normal development; workspace writes and common commands allowed; sensitive paths and dangerous operations restricted; sensible network limits where supported
- **Autonomous:** broad freedom inside the workspace, including dependency workflows; critical credential and filesystem protections stay, along with dangerous-action limits; minimal prompts; must **never** mean unrestricted
- **Strict:** more aggressive limits; approval for more capabilities; stricter network and filesystem rules; limits on destructive operations

Keep the number of settings small.

### 4.4 Runtime protection

Covers filesystem restrictions, workspace boundaries, sensitive paths, dangerous commands, network limits, tool-call interception, permission enforcement, and event recording.

Always distinguish:

1. Agent-level permission checks
2. Hook interception
3. OS-enforced restrictions

These are **not** equivalent. Hooks do not necessarily constrain subprocesses or alternative execution paths, so use OS sandboxing where appropriate. Never claim complete protection just because a hook or config is installed.

### 4.5 Activity

- Record agent and session, tool calls and commands, filesystem activity where observable, decisions, blocks, warnings, and config changes
- Avoid excessive logging
- Redact secrets by default
- Distinguish observed events from inferred or unobservable ones

### 4.6 Verification

Use safe tests: try a protected credential path, a write outside the workspace, a prohibited destructive operation, and a prohibited network connection; check that hooks are installed and working.

Never test by deleting real files, exposing real credentials, or contacting malicious endpoints.

Report each result as one of:

- Enforced and verified
- Configured but not verified
- Advisory only
- Unsupported
- Failed

Never show an unqualified green status without demonstrated enforcement.

### 4.7 Regression scenarios

Save a discovered failure and rerun it later. Secondary to the MVP.

## 5. Architecture

### Principles

1. Local-first
2. Modular and adapter-based
3. Minimal dependencies
4. Deterministic decisions
5. Native OS security where possible
6. No LLM authorizes sensitive operations
7. Fail safe when enforcement is unavailable
8. Preserve user config
9. Transparent coverage
10. A core independent of any provider

### Components

- **Core engine:** policy, decisions, rules, risk classification, events
- **Agent adapters**
- **Enforcement layer:** OS restrictions, sandboxing, filesystem and network rules, native permissions (kept separate from hook logic)
- **Activity engine:** recording and redaction
- **Verification engine**
- **UI:** CLI and simple setup first; a GUI only if it materially helps

### Proposed layout

Create pieces only when needed:

```text
src/scope/
  core/{engine,policy,events,models}.py
  adapters/{base.py,cursor/,claude_code/,codex/}
  enforcement/{base,filesystem,process,network}.py
  verification/{runner,checks,reports}.py
  activity/{recorder,storage}.py
  config/{loader,profiles}.py
  cli/main.py
tests/{unit,integration,security,fixtures}
examples/
docs/
pyproject.toml
README.md
LICENSE
.gitignore
```

### Stack

- Python, with a Typer CLI
- YAML config and Pydantic validation
- JSONL events, plus SQLite if needed
- Pytest for tests
- uv / PyPI packaging
- A future TypeScript UI

Do **not** introduce PostgreSQL, FastAPI, Docker Compose, or a cloud backend. macOS enforcement may need native integration or selected system utilities; research before assuming Python alone is enough.

## 6. Threat model (summary)

**In scope:** filesystem (credentials, out-of-workspace writes, deletes, SSH and cloud config); processes (destructive commands, privileged operations, dangerous scripts, system changes); network (exfiltration, unapproved services, internal services); agent and tool behaviour (malicious prompts, unsafe MCP use, permission escalation, out-of-scope actions).

**Out of scope:** EDR, malware analysis, SIEM, full OS compromise, a compromised administrator account, universal prompt-injection protection, and correctness of generated code.

See `THREAT_MODEL.md` for trust assumptions and bypass paths.

## 7. Roadmap (do not skip Phase 0)

See `ROADMAP.md` and `PHASE1_PLAN.md`.

- **Phase 0:** research and feasibility; PoC with genuine OS enforcement
- **Phase 1:** foundation — CLI, detect first agent, backup / profiles / rollback
- **Phase 2:** runtime protection
- **Phase 3:** activity and verification
- **Phase 4:** Claude Code and Codex adapters
- **Phase 5:** only after adoption — GUI, custom policies, MCP security, SDK, optional hosted team features

## 8. MVP

**Required:** local install with one integration; three profiles; backup and rollback; basic filesystem protection and selected dangerous-operation limits; event recording; status and configuration verification; safe uninstall.

**Excluded:** hosted services, accounts, multi-user setups, enterprise dashboards, AI threat detection, custom LLMs, universal framework support, a full SDK, and complex red-teaming.

**Success criteria:**

1. Install in under 5 minutes
2. No YAML needed for the happy path
3. Normal workflows still work
4. At least 3 boundaries demonstrated
5. Blocks genuinely prevent the action
6. Accurate activity history
7. Config can be restored
8. Limitations reported clearly
9. No cloud needed
10. An external developer can follow the docs unaided

## 9. Engineering standards

- No unnecessary credential storage; redact by default
- No external transmission by default; no silent config changes; support rollback
- Use safe temp directories for tests; never run destructive tests on real data
- Validate inputs; handle symlinks and path traversal
- Account for process inheritance and subprocesses
- Never rely on shell-string matching as the sole boundary
- Document limits; treat missing enforcement as an explicit status
- Test failure and bypass scenarios; keep dependencies minimal and audited
- Enforcement fails safe; logging / telemetry failures must not break development (distinct failure policies)

## 10. Design

- A polished developer utility, not enterprise software
- Minimal config, plain language, clear status
- Good defaults and few interruptions
- Transparent, private, and fast
- Example copy: "Your coding agent can modify this project but cannot access your SSH keys."
- Advanced settings expose the technical details

## 11. Agent instructions

- Read the whole spec and inspect the repo first
- Do not assume the architecture is validated; start with Phase 0
- Research mechanisms and bypasses; write a concise feasibility report and architecture proposal; wait for review
- Keep it simple and modular; no overengineering; nothing outside the phase
- Write tests as you go; document assumptions
- Preserve config; do not change system settings silently
- Never claim a restriction works without a verification test
- Isolate platform code; use typed Python
- Correctness over feature count
- Maintain: `PRODUCT_SPEC`, `THREAT_MODEL`, `ARCHITECTURE`, `COMPATIBILITY`, `ROADMAP`, `DECISIONS`
- For each phase: define tasks, find dependencies, build the smallest complete increment, test, report, document limits, request review
- A task is not complete until tested against its acceptance criteria

## 12. Vision

Possible later directions: MCP protection, general agent runtime security, developer-owned policies, analytics, regression testing, framework-independent integrations, and team-wide configuration. Expansion follows adoption.

**Initial goal:** give developers the confidence to let agents work autonomously without unlimited authority.
