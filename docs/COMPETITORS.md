# Scope — Competitor Analysis (Phase 0)

**Verified:** 2026-12-01 via public GitHub repositories and project docs.  
Stars and descriptions change; treat numbers as a snapshot.

## Snapshot table

| Project | Exists? | License | Stars (approx.) | Primary job | Overlap with Scope |
| --- | --- | --- | --- | --- | --- |
| [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) | Yes | MIT | ~27.9k | LLM/agent evals + red teaming + CI | Verification/testing mindset; not local FS enforcement |
| [NVIDIA/garak](https://github.com/NVIDIA/garak) | Yes | Apache-2.0 | ~10.3k | LLM vulnerability scanner | Pre-deploy probing; not coding-agent OS boundaries |
| [secureagentics/Adrian-OSS](https://github.com/secureagentics/Adrian-OSS) (also referenced as Adrian) | Yes | Apache-2.0 | ~602 | Runtime monitor/control of tool calls + reasoning | Closest runtime competitor; heavier stack / classifier focus |
| [pipelab-org/pipelock](https://github.com/pipelab-org/pipelock) | Yes | Apache-2.0 core (+ ELv2 enterprise) | ~1.0k | Agent egress / MCP firewall + signed receipts | Network/MCP mediation; weak on local filesystem |
| Native Cursor / Claude Code / Codex controls | Yes | Proprietary product features | n/a | Permissions, hooks, OS sandboxes | Must configure/verify, not blindly duplicate |

## Promptfoo

- **URL:** https://github.com/promptfoo/promptfoo · https://promptfoo.dev  
- **What it does now:** Declarative evaluation of prompts, agents, and RAG; red-team plugins; CI integration; model comparison. Used widely for regression and security *testing*.
- **What it is not:** A local companion that installs OS sandbox profiles or blocks `~/.ssh` reads during an interactive Cursor session.
- **Scope relationship:** Complementary. Scope’s verification engine can later emit Promptfoo-style scenarios; Promptfoo does not replace Scope’s enforcement layer.

## Garak

- **URL:** https://github.com/NVIDIA/garak  
- **What it does now:** Probe LLMs for jailbreaks, leakage, toxicity, and related weaknesses; reporting for model/app risk assessment.
- **What it is not:** An agent execution firewall or filesystem policy engine.
- **Scope relationship:** Complementary for model-level risk. Scope focuses on tool/FS/network authority of coding agents.

## Adrian (Secure Agentics)

- **URLs:** https://github.com/secureagentics/Adrian-OSS · docs https://docs.adrian.secureagentics.ai · PyPI `adrian-sdk`  
- **Note:** Older references to `secureagentics/Adrian` resolve to the OSS project / product line; the public OSS repo checked on 2026-12-01 is **Adrian-OSS**.
- **What it does now:** Runtime monitoring and optional blocking based on tool activity **and** reasoning traces; SDKs for LangChain/LangGraph, Anthropic, TypeScript; Claude Code plugin; optional managed dashboard; self-host path with Docker + local classifier GPU stack.
- **Strengths:** In-flight intervention, remit/policy framing, multi-framework SDKs.
- **Gaps vs Scope goals:** Heavier ops story (Docker/GPU self-host), classifier-centric decisions (Scope principle: **no LLM authorizes sensitive operations**), less emphasis on macOS Seatbelt/Landlock-style OS path enforcement and tiny local DX for indie Cursor users.
- **Scope relationship:** Closest runtime peer. Scope differentiates on local-first CLI, deterministic policy, OS enforcement, and verification honesty.

## Pipelock

- **URL:** https://github.com/pipelab-org/pipelock · https://pipelab.org  
- **What it does now:** Open-source AI agent firewall mediating HTTP, WebSocket, MCP, and A2A; scans for exfiltration, SSRF, prompt injection, tool poisoning; MCP tool policy; mediator-signed action receipts; works with Claude Code, Codex, Cursor, and others **when traffic is routed through it**.
- **Strengths:** Network/MCP content inspection and audit evidence outside the agent.
- **Gaps vs Scope goals:** Does not OS-confine local filesystem operations that never hit the proxy; enterprise multi-agent features under ELv2.
- **Scope relationship:** Natural complement — Scope for FS/exec boundaries, Pipelock for egress/MCP. Avoid reinventing a full MITM proxy in MVP.

## Newer / adjacent projects (also exist)

Checked 2026-12-01; useful as landscape, not MVP dependencies:

| Project | URL | Capsule |
| --- | --- | --- |
| **aisan** | https://github.com/schuay/aisan | Runs coding agents in a box with Seatbelt (macOS) / namespaces (Linux), credential-free guest, host-side model proxy |
| **Hazmat** | https://github.com/dredozubov/hazmat | macOS-oriented: dedicated agent user + Seatbelt + `pf` + DNS blocks + snapshots |
| **Sandy** | https://github.com/rappdw/sandy | Docker-layered isolation (network, FS, credentials) for agents — heavy for Scope’s no-Docker Phase 0 machine |
| **agent-sandbox** | https://github.com/mattolson/agent-sandbox | Docker/Colima sandbox + mitmproxy egress + secret injection |
| **Gondolin** | https://github.com/earendil-works/gondolin | Local micro-VMs with programmable FS/HTTP policy |
| **Zed agent sandboxing** | https://github.com/zed-industries/zed (docs) | Editor-native Seatbelt/bwrap for terminal/fetch tools |

These validate demand for OS-level containment. Scope’s wedge remains: **lightweight local profiles + adapters for Cursor/Claude/Codex + verify-what-you-claim**, without requiring Docker/VMs for the MVP.

## Positioning takeaway

1. **Do not compete with Promptfoo/Garak on eval breadth** — integrate verification later.
2. **Do not compete with Pipelock on deep egress DLP** — leave room to compose.
3. **Do compete with Adrian on indie local DX**, but win with deterministic OS enforcement and transparent coverage labels rather than classifier-only blocking.
4. **Treat native agent sandboxes as platforms to configure**, not ignore.
