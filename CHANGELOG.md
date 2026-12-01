# Changelog

## Unreleased

### Fixed
- **Wrap hints use non-login `/bin/bash -c`** so Seatbelt no longer prints
  `~/.profile` / `~/.cargo/env: Operation not permitted` on every wrapped
  command. Legacy `-lc` remains accepted by the wrap matcher.
- **`scope run -w <ws>` chdirs into the workspace** when the caller cwd is
  outside it (keeps cwd when already inside). Relative writes from an outside
  shell therefore land in the project. `os_run` activity logs `cwd`.

## 0.3.x (Phase 3)

- D023–D027: wrap require-`scope run`, stable `~/.scope/runtime`, refuse HOME as
  workspace, Seatbelt process-info probing, live hook checks.
