"""Launch Phase 1 hardening: integrity, permissions, resilient hook runner."""

from __future__ import annotations

from scope.hardening.alerts import (
    clear_python_missing_alert,
    python_missing_alert_active,
    raise_python_missing_alert,
)
from scope.hardening.integrity import (
    IntegrityReport,
    check_integrity,
    integrity_path,
    record_integrity,
    repair_integrity,
)
from scope.hardening.permissions import harden_scope_tree, permission_problems

__all__ = [
    "IntegrityReport",
    "check_integrity",
    "clear_python_missing_alert",
    "harden_scope_tree",
    "integrity_path",
    "permission_problems",
    "python_missing_alert_active",
    "raise_python_missing_alert",
    "record_integrity",
    "repair_integrity",
]
