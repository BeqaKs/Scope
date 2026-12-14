# Scope Guard — FAQ

Short answers for people installing Scope. Deeper install paths live in
[`INSTALL.md`](INSTALL.md); agent coverage in [`AGENTS_SUPPORT.md`](AGENTS_SUPPORT.md).

## Privacy

### Does Scope send data anywhere?

No. Scope Guard is local-first: policy decisions, install state, and activity
history stay on your machine under `~/.scope`. There is no mandatory account,
backend, or telemetry.

### Does it upload my source code or agent chats?

No. Hooks receive tool-call payloads from your local agents (paths, commands,
and similar). Scope does not ship that content to a Scope cloud service.

### What does ScopeBar read?

The menu bar app reads the same local activity log and doctor/status output the
CLI uses. It does not open a network listener by default.

## Everyday use

### How do I see what was blocked?

```bash
scope activity --blocked
scope activity --min-severity medium
```

On macOS, ScopeBar shows a live feed and high/severe notifications.

### How do I protect a client folder?

```bash
scope protect '~/Clients/**' --name 'Client files'
scope rules
scope rules check '~/Clients/acme/nda.pdf'
```

Details: [`RULES.md`](RULES.md).

### How do I update?

```bash
scope update                 # Homebrew upgrades when installed via the tap
scope update --check         # show installed vs available; change nothing
```

While tap release assets are private, keep `HOMEBREW_GITHUB_API_TOKEN` set (or
stay logged into `gh`) so brew can download updates. `scope update` can reuse
`gh auth token` for the brew subprocess when the env var is unset — the token is
never printed.

### How do I change the policy preset?

```bash
scope profiles               # list balanced / autonomous / strict
scope profile balanced       # re-apply for the default adapter (cursor)
scope profile strict -a all  # every shipped adapter
```

`scope profile` defaults to `-a cursor`. Pass `-a claude-code`, `codex`, and so
on for a single agent.

## Uninstall

```bash
scope uninstall -y
brew uninstall --cask scope-bar   # if you installed the cask
brew uninstall scope-guard
```

`scope uninstall` removes hooks, restores pre-install backups when present, asks
ScopeBar to drop its login item, and leaves allow-only stubs so open agent
sessions keep working. Restart agents to finish clearing hooks. Only
`brew uninstall --cask scope-bar` removes a brew-managed ScopeBar.app.

## Troubleshooting

### Doctor says configured-unverified

That label means hooks are installed but live probes have not passed yet. Run
`scope verify` / use the agent once, then `scope doctor` again. Scope will not
claim “enforced” without evidence.

### Codex looks inactive

Trust the Scope guard once: answer yes in `scope init`, run
`scope setup --adapter codex --trust-codex-hooks`, or use `/hooks` inside Codex.
Until then doctor/status hard-fail for Codex trust.

### Something feels broken

```bash
scope doctor
scope repair
scope doctor
```

Still stuck? See [`BETA.md`](BETA.md) for private-tap beta notes, or open an
issue with `scope --version` and the doctor output (redact paths you care about).

## Packaging status

| Channel | Status |
| --- | --- |
| GitHub repo `BeqaKs/Scope` | Public source |
| Homebrew tap `beqaks/tap` | Available; release assets may still need a GitHub token |
| Homebrew core | Not submitted |
| PyPI `scope-guard` | Not published for general install yet |

The unrelated PyPI project [`scope`](https://pypi.org/project/scope/) is a
metrics package — not Scope Guard.
