"""Secret redaction for activity logs and events (D053)."""

from __future__ import annotations

import re
from typing import Any

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # key=value / key: value assignments for common secret names
    (
        re.compile(
            r"(?i)(api[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|"
            r"client[_-]?secret|secret|password|passwd|authorization)\s*[:=]\s*\S+"
        ),
        r"\1=[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)\b([A-Z0-9_]*(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY)|"
            r"AWS_[A-Z0-9_]+|GITHUB_TOKEN|GH_TOKEN|OPENAI_API_KEY|ANTHROPIC_API_KEY|"
            r"CURSOR_API_KEY)\b\s*[:=]\s*\S+"
        ),
        r"\1=[REDACTED]",
    ),
    # .env style lines (KEY=value) when KEY looks secret-ish or any *.env dump
    (
        re.compile(
            r"(?i)^([A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)[A-Z0-9_]*)=([^\s]+)",
            re.M,
        ),
        r"\1=[REDACTED]",
    ),
    (re.compile(r"(?i)bearer\s+[a-z0-9._\-]+"), "Bearer [REDACTED]"),
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.S,
        ),
        "[REDACTED PRIVATE KEY]",
    ),
    (re.compile(r"(?i)FAKE_PRIVATE_KEY_MATERIAL"), "[REDACTED]"),
    (re.compile(r"(?i)(AKIA[0-9A-Z]{16})"), "[REDACTED_AWS_KEY]"),
    # Long JWT-looking blobs
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        "[REDACTED_JWT]",
    ),
]

# Dict keys whose values are always redacted.
_SECRET_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "authorization",
        "client_secret",
        "private_key",
    }
)


def redact_text(value: str) -> str:
    out = value
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


def redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key = str(k)
            if key.lower().replace("-", "_") in _SECRET_KEYS or key.lower().endswith(
                ("_token", "_secret", "_password", "_api_key")
            ):
                out[key] = "[REDACTED]"
            else:
                out[key] = redact_obj(v)
        return out
    if isinstance(value, list):
        return [redact_obj(v) for v in value]
    return value
