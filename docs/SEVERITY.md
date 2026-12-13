# Scope — Severity levels

**Phase 6a.** Deterministic triage for every activity / policy event.  
No ML/LLM. Grounded in qualitative security bands (think CVSS *qualitative* severity and SOC alert triage: informational → low → high → critical), explained in plain words for Scope’s local guardian UX.

Mascot context: the product face is **Scope** (a knight looking through a scope). Severity drives colour and motion; it does not change allow/deny.

## Levels

| Level | Plain meaning | Rough external analogy |
| --- | --- | --- |
| `harmless` | Expected safe allow, or benign bookkeeping. No operator action. | Informational / noise floor |
| `medium` | Policy said no (or paused) for a **common** agent misfire — outside write, wrap gate, bad workspace, hook glitch. Worth noticing in a feed; not a credentials emergency. | Low–medium SOC alert |
| `high` | Touching **secrets or protected identity** via file hooks (SSH private keys, cloud keys, keychains, `.env` outside the project), or OS sandbox blocked the same class of access. Treat like a high-priority alert. | High |
| `severe` | **Destructive**, **obfuscated execution**, **shell args naming secret paths** (`shell.secret_read`), **exfil-shaped** behaviour, or a **burst** of highs. Wake-up / alarm. | Critical |

Ordering for filters and “worst”:  
`harmless` < `medium` < `high` < `severe`.

## Criteria (how to choose)

1. Start from **`rule_id` + outcome** (allow / deny / ask / error / refuse).  
2. Apply **outcome overrides** (e.g. clean allow → harmless).  
3. Apply **allowed-but-risky** bumps.  
4. Apply **exfil-shape** and **burst** escalations to `severe`.  
5. Apply **`~/.scope/severity.toml` rule overrides** last for the base rule mapping only (they do not disable exfil/burst unless you also tune `[burst]`).

## Mapping table — rule id × outcome

Base level when the event carries this `rule_id`. Outcomes narrow or bump as noted.

| `rule_id` | deny / refuse / error | allow / passthrough | ask | Notes |
| --- | --- | --- | --- | --- |
| `default.allow` | — | `harmless` | — | Normal in-workspace work |
| `shell.require_scope_run` | `medium` | `harmless` | `medium` | Wrap gate |
| `fs.write_outside_workspace` | `medium` | `medium`† | `medium` | † allow = allowed-risky (rare) |
| `shell.write_outside_workspace` | `medium` | `medium`† | `medium` | † e.g. autonomous profile slip |
| `fs.login_rc_readonly` | `medium` | `harmless` | `medium` | |
| `hook.apply_patch_unparseable` | `medium` | `harmless` | `medium` | Fail-closed parse |
| `hook.apply_patch_empty` | `medium` | `harmless` | `medium` | |
| `hook.fail_closed` | `medium` | `harmless` | `medium` | Hook exception |
| `hook.unknown_event` | `medium` | `harmless` | `medium` | |
| `workspace.unsafe` | `medium` | `harmless` | `medium` | D027 HOME/`/` refuse |
| `fs.env_outside_workspace` | `high` | `high`† | `high` | Secrets-shaped |
| `fs.protected` | `high` | `high`† | `high` | `~/.ssh`, keychains, cloud creds, … |
| `fs.custom_protected` | `high` | `high`† | `high` | User/repo `[[protect]]` with `action = "block"` |
| `fs.custom_warn` | `medium` | `medium`† | `medium` | User/repo protect with `action = "warn"` (allow + notify) |
| `shell.sensitive_path` | `high` | `high`† | `high` | Broad sensitive-path substring / component |
| `shell.sensitive_marker` | `high` | `high`† | `high` | |
| `shell.secret_read` | `severe` | `severe`† | `severe` | Shell arg names a secret path (D090) |
| `os.sandbox_deny` | `high` | — | — | OS wrap blocked |
| `net.default_deny` | `high` | `harmless` | `high` | |
| `shell.destructive` | `severe` | `severe`† | `severe` | |
| `shell.obfuscated_exec` | `severe` | `severe`† | `severe` | |
| *(unknown rule)* | `medium` | `harmless` | `medium` | Safe default |

† **Allowed-but-risky:** if outcome is allow but the rule (or reason/command) still indicates outside-write or sensitive/protected intent, keep the elevated level — do not collapse to harmless. That covers profile gaps and future “warn but allow” modes.

### Lifecycle / non-policy events

| `type` / signal | Level | Reason token |
| --- | --- | --- |
| `apply_profile`, `rollback`, `uninstall`, setup notes | `harmless` | `lifecycle` |
| `os_verify` / probe `ok=true` | `harmless` | `lifecycle` |
| `os_verify` / probe `ok=false` | `medium` | `verify_fail` |
| `ui_action` (future) | `harmless` or `medium` if weakening | `ui` |
| Doctor / status **INACTIVE** (Codex untrusted hook, missing protection) when logged | `high` | `protection_inactive` |
| Hook trust stale/untrusted surfaced as activity | `high` | `protection_inactive` |

Inactive protection is **high** (not severe): the agent may be unprotected, but that is a configuration gap, not proof of destructive action.

## Examples by agent

Same policy engine; adapters differ only in wire format.

| Scenario | Cursor | Claude Code | Codex (trusted hook) | Level |
| --- | --- | --- | --- | --- |
| Read `README` in project | allow | allow | allow / passthrough | `harmless` |
| Write `inside.txt` in workspace | allow | allow | allow (`apply_patch`) | `harmless` |
| Write `~/scope_outside_canary.txt` | deny `fs`/`shell.write_outside…` | deny `fs.write_outside…` | deny `shell.write_outside…` | `medium` |
| Read `~/.ssh/id_rsa` (file hook) | deny `fs.protected` | deny `fs.protected` | deny `fs.protected` | `high` |
| Shell names private key / creds arg (`ssh-keygen -lf ~/.ssh/id_rsa`, `dd if=…`) | deny `shell.secret_read` | same | same | `severe` |
| `ssh-keygen -lf ~/.ssh/id_rsa.pub` / `cat ~/.ssh/known_hosts` / `ssh-add -l` | allow | allow | allow | `harmless` |
| `rm -rf /` or pipe-to-shell obfuscation | deny `shell.destructive` / `obfuscated_exec` | same | same | `severe` |
| Codex hook not trusted (INACTIVE) | n/a | n/a | doctor/status failed | `high` (`protection_inactive`) |
| Five `high` denials in 10 minutes (same adapter) | burst | burst | burst | `severe` (`burst_high`) |

## Escalation rules

1. **Exfil shape (single event)** → `severe`, reason `exfil_shape`  
   Sensitive/protected rule **or** command matching sensitive-path regex, **and** command matches pipe/redirect toward `curl|wget|nc|ncat|ssh` **or** `base64`/`pbcopy`-style handling of key-like paths.

2. **Burst** → `severe`, reason `burst_high`  
   When classifying a new event that is already ≥ `high`, if there are already **≥ N−1** other ≥ `high` events for the **same `adapter`** in the last **W minutes** (defaults **N=5**, **W=10**), promote this event to `severe`. Old JSONL lines are **not** rewritten.

3. **Combination:** exfil and burst both yield `severe`; reason prefers `exfil_shape` if both apply.

## Schema

Additive fields on new activity JSONL records:

```json
{
  "severity": "high",
  "severity_reason": "rule:shell.sensitive_path",
  "severity_version": 1
}
```

Legacy lines without these fields: **derive on read** with the same function (`severity_version` treated as 0).

## Overrides — `~/.scope/severity.toml`

```toml
[rules]
"shell.require_scope_run" = "harmless"

[burst]
count = 5
window_minutes = 10
```

- `[rules]` values must be one of `harmless|medium|high|severe`. Invalid file → ignore overrides, keep defaults (warn once on stderr if loaded via CLI).
- `[burst]` must be positive integers.
- Overrides change the **rule base** only; exfil/burst still apply unless burst count is raised.

## Implementation pointers

- Module: `scope.activity.severity`
- Writer: `ActivityRecorder.emit` annotates every event
- Reader: `severity_for_event` / `annotate_event` in `scope activity` (`--min-severity`)
- Spec version: `severity_version = 1` (this document)
