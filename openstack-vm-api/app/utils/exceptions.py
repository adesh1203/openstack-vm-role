"""
Domain-specific exception hierarchy.
Each exception maps cleanly to an HTTP status code in the exception handlers.
"""

from __future__ import annotations


class VMAPIError(Exception):
    """Base for all application exceptions."""
    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, detail: object | None = None) -> None:
        self.message = message
        self.detail = detail
        super().__init__(message)


# ── 400 Bad Request ───────────────────────────────────────────────────────────

class ValidationError(VMAPIError):
    status_code = 400
    error_code = "VALIDATION_ERROR"


class InvalidStateTransition(VMAPIError):
    """e.g. trying to start an already-running VM."""
    status_code = 409
    error_code = "INVALID_STATE_TRANSITION"


# ── 401 / 403 ─────────────────────────────────────────────────────────────────

class AuthenticationError(VMAPIError):
    status_code = 401
    error_code = "AUTHENTICATION_FAILED"


class AuthorizationError(VMAPIError):
    status_code = 403
    error_code = "FORBIDDEN"


# ── 404 Not Found ─────────────────────────────────────────────────────────────

class VMNotFoundError(VMAPIError):
    status_code = 404
    error_code = "VM_NOT_FOUND"

    def __init__(self, vm_id: str) -> None:
        super().__init__(f"VM '{vm_id}' not found", detail={"vm_id": vm_id})


class FlavorNotFoundError(VMAPIError):
    status_code = 404
    error_code = "FLAVOR_NOT_FOUND"


class ImageNotFoundError(VMAPIError):
    status_code = 404
    error_code = "IMAGE_NOT_FOUND"


# ── 409 Conflict ─────────────────────────────────────────────────────────────

class QuotaExceededError(VMAPIError):
    status_code = 409
    error_code = "QUOTA_EXCEEDED"


# ── 503 Service Unavailable ───────────────────────────────────────────────────

class OpenStackConnectionError(VMAPIError):
    status_code = 503
    error_code = "OPENSTACK_UNAVAILABLE"


class OpenStackOperationError(VMAPIError):
    status_code = 502
    error_code = "OPENSTACK_OPERATION_FAILED"
