"""Honest coverage labels — never collapse to an unqualified green check."""

from __future__ import annotations

from enum import Enum


class CoverageLabel(str, Enum):
    ENFORCED_VERIFIED = "enforced-verified"
    CONFIGURED_UNVERIFIED = "configured-unverified"
    ADVISORY = "advisory"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value
