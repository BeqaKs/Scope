"""Classify OS-sandbox denials for activity history (honest evidence)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from scope.core.policy import SENSITIVE_SHELL_RE

# Stderr/stdout markers that indicate an OS sandbox / permission deny.
# Observed when these appear; otherwise we may still infer for sensitive argv.
_SANDBOX_DENY_RE = re.compile(
    r"(?i)(operation not permitted|permission denied|eperm|"
    r"landlock|sandbox:|denied by policy|not permitted)"
)


@dataclass(frozen=True)
class OsRunDenial:
    rule_id: str
    reason: str
    evidence: str  # observed | inferred


def classify_os_run_denial(
    *,
    argv: Sequence[str],
    returncode: int,
    stderr: str = "",
    stdout: str = "",
) -> OsRunDenial | None:
    """Return a denial classification when the sandboxed command was blocked.

    Does not treat ordinary nonzero exits (e.g. pytest failures) as blocks unless
    stderr shows a sandbox/permission marker or the argv targets a sensitive path.
    """
    if returncode == 0:
        return None

    combined = f"{stderr or ''}{stdout or ''}"
    # Profile parse/load failures (e.g. unbound Seatbelt op, exit 65) are not denials.
    from scope.enforcement.seatbelt import is_profile_load_failure

    if is_profile_load_failure(returncode=returncode, stderr=stderr, stdout=stdout):
        return None

    # Never keep file contents — truncate and strip obvious key blobs before reason.
    snippet = combined.replace("\n", " ").strip()[:160]
    has_marker = bool(_SANDBOX_DENY_RE.search(combined))
    argv_text = " ".join(str(a) for a in argv)
    sensitive = bool(SENSITIVE_SHELL_RE.search(argv_text))

    if has_marker:
        reason = snippet or f"sandbox deny (rc={returncode})"
        return OsRunDenial(
            rule_id="os.sandbox_deny",
            reason=reason,
            evidence="observed",
        )
    if sensitive:
        return OsRunDenial(
            rule_id="os.sandbox_deny",
            reason=f"sensitive path under sandbox failed (rc={returncode})",
            evidence="inferred",
        )
    return None
