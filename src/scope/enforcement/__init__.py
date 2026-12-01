"""OS enforcement backends (Seatbelt / Landlock)."""

from scope.enforcement.wrap import run_sandboxed, verify_os_boundaries

__all__ = ["run_sandboxed", "verify_os_boundaries"]
