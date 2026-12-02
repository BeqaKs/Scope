# Scope Guard — macOS menu bar (Phase 6d)

SwiftUI `MenuBarExtra` app (macOS **13+**). **Build only on Beqa’s Mac** — the homelab does not compile Swift.

## Layout

| Path | Role |
| --- | --- |
| `ScopeBar/` | SwiftPM package (`ScopeBarCore` + `ScopeBar` executable) |
| `build.sh` | `swift build` → `dist/ScopeBar.app` + ad-hoc `codesign -s -` |
| `run.sh` | Build if needed, then `open` the `.app` |

`Info.plist` sets `LSUIElement=true` (menu-bar agent, no Dock icon).

## Mac commands

```bash
# Build .app (release)
bash macos/build.sh

# Debug build
bash macos/build.sh debug

# Launch
bash macos/run.sh
# or: open macos/dist/ScopeBar.app

# Unit tests (JSONL parser + knight state)
cd macos/ScopeBar && swift test
```

Requires: Xcode 15+ / CLT with **Swift 5.9+**, and `scope` on PATH (or `SCOPE_CLI`).

## Behaviour

- Read-only: tails `~/.scope/logs/activity.jsonl`, runs `scope doctor --json`
- Knight moods: idle / allow / block / severity flash / inactive (doctor INACTIVE)
- Popover: severity counts, recent medium+, agent status, quick actions
- Notifications: high/severe only, 2‑min rate limit, pause toggle
- **Start at login** via `SMAppService` (dock menu toggle reflects `mainApp.status`)
- CLI contract (`docs/design/DISTRIBUTION.md`): `--register-login-item`,
  `--unregister-login-item`, `--quit`; optional `scopebar://` URL scheme
- Single instance: a second `open -na` forwards flags via
  `DistributedNotificationCenter` and exits (one menu bar icon)
- Reads `~/.scope/install.json` for CLI path + version; subtle **Update available**
  hint when stamp version ≠ `CFBundleShortVersionString`
- `build.sh` sets plist version from repo `pyproject.toml` (shared semver)

Sprite frames live in `ScopeBarCore/KnightSprite.swift` — 6c PNG sheets load via `loadPNGSheet`.
