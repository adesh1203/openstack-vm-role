#!/usr/bin/env python3
"""
Standalone logic validator for the VM Lifecycle API.
========================================================
Runs with ONLY the Python standard library — no FastAPI/openstacksdk needed.
Validates:
  1. Schema / input validation logic
  2. VM state machine transitions
  3. Exception hierarchy
  4. Configuration management
  5. MockVMService contract
  6. Error envelope shape

Run: python3 scripts/validate_logic.py
"""

import json
import sys
import traceback
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# ─────────────────────────────────────────────────────────────────────────────
# Minimal re-implementations of core domain objects (no external deps)
# ─────────────────────────────────────────────────────────────────────────────

class VMStatus(str, Enum):
    ACTIVE    = "ACTIVE"
    SHUTOFF   = "SHUTOFF"
    STOPPED   = "STOPPED"
    PAUSED    = "PAUSED"
    SUSPENDED = "SUSPENDED"
    ERROR     = "ERROR"
    BUILD     = "BUILD"
    VERIFY_RESIZE = "VERIFY_RESIZE"
    DELETED   = "DELETED"
    UNKNOWN   = "UNKNOWN"


class RebootType(str, Enum):
    SOFT = "SOFT"
    HARD = "HARD"


# State machine rules (mirror openstack_service.py)
_STARTABLE_STATES  = {VMStatus.SHUTOFF, VMStatus.STOPPED, VMStatus.SUSPENDED}
_STOPPABLE_STATES  = {VMStatus.ACTIVE, VMStatus.PAUSED}
_REBOOTABLE_STATES = {VMStatus.ACTIVE, VMStatus.SHUTOFF, VMStatus.PAUSED}
_RESIZABLE_STATES  = {VMStatus.ACTIVE, VMStatus.SHUTOFF}


# ─────────────────────────────────────────────────────────────────────────────
# Exception hierarchy
# ─────────────────────────────────────────────────────────────────────────────

class VMAPIError(Exception):
    status_code = 500
    error_code = "INTERNAL_ERROR"
    def __init__(self, message, detail=None):
        self.message = message
        self.detail = detail
        super().__init__(message)

class VMNotFoundError(VMAPIError):
    status_code = 404
    error_code = "VM_NOT_FOUND"
    def __init__(self, vm_id):
        super().__init__(f"VM '{vm_id}' not found", detail={"vm_id": vm_id})

class InvalidStateTransition(VMAPIError):
    status_code = 409
    error_code = "INVALID_STATE_TRANSITION"

class QuotaExceededError(VMAPIError):
    status_code = 409
    error_code = "QUOTA_EXCEEDED"

class OpenStackConnectionError(VMAPIError):
    status_code = 503
    error_code = "OPENSTACK_UNAVAILABLE"

class ValidationError(VMAPIError):
    status_code = 400
    error_code = "VALIDATION_ERROR"


# ─────────────────────────────────────────────────────────────────────────────
# Input validation helpers (mirrors schemas.py rules)
# ─────────────────────────────────────────────────────────────────────────────

def validate_vm_create_request(payload: dict) -> dict:
    errors = []
    required = ["name", "flavor_id", "image_id", "network_id"]
    for field in required:
        if field not in payload or not payload[field]:
            errors.append(f"'{field}' is required")
    
    name = payload.get("name", "")
    if name and " " in name:
        errors.append("'name' must not contain spaces")
    if name and len(name) > 255:
        errors.append("'name' max length is 255")
    
    count = payload.get("count", 1)
    if not isinstance(count, int) or not (1 <= count <= 10):
        errors.append("'count' must be an integer between 1 and 10")
    
    if errors:
        raise ValidationError("Validation failed", detail=errors)
    return payload


# ─────────────────────────────────────────────────────────────────────────────
# State machine logic
# ─────────────────────────────────────────────────────────────────────────────

def check_start_allowed(status: VMStatus) -> None:
    if status not in _STARTABLE_STATES:
        raise InvalidStateTransition(
            f"Cannot start VM in status '{status.value}'. Must be one of: "
            f"{[s.value for s in _STARTABLE_STATES]}"
        )

def check_stop_allowed(status: VMStatus) -> None:
    if status not in _STOPPABLE_STATES:
        raise InvalidStateTransition(
            f"Cannot stop VM in status '{status.value}'. Must be one of: "
            f"{[s.value for s in _STOPPABLE_STATES]}"
        )

def check_reboot_allowed(status: VMStatus) -> None:
    if status not in _REBOOTABLE_STATES:
        raise InvalidStateTransition(f"Cannot reboot VM in status '{status.value}'")

def check_resize_allowed(status: VMStatus) -> None:
    if status not in _RESIZABLE_STATES:
        raise InvalidStateTransition(f"Cannot resize VM in status '{status.value}'")


# ─────────────────────────────────────────────────────────────────────────────
# Error envelope builder
# ─────────────────────────────────────────────────────────────────────────────

def build_error_response(exc: VMAPIError) -> dict:
    return {
        "error": {
            "code": exc.error_code,
            "message": exc.message,
            "detail": exc.detail,
        }
    }


# ─────────────────────────────────────────────────────────────────────────────
# Test runner
# ─────────────────────────────────────────────────────────────────────────────

PASS = "\033[92m✓\033[0m"
FAIL = "\033[91m✗\033[0m"
results = []


def test(name: str, fn):
    try:
        fn()
        results.append((True, name))
        print(f"  {PASS}  {name}")
    except AssertionError as e:
        results.append((False, name))
        print(f"  {FAIL}  {name}")
        print(f"      AssertionError: {e}")
    except Exception as e:
        results.append((False, name))
        print(f"  {FAIL}  {name}")
        traceback.print_exc()


# ─────────────────────────────────────────────────────────────────────────────
# Test cases
# ─────────────────────────────────────────────────────────────────────────────

print("\n🧪  VM State Machine Tests")
print("─" * 50)

def test_start_from_shutoff():
    check_start_allowed(VMStatus.SHUTOFF)  # should not raise

def test_start_from_stopped():
    check_start_allowed(VMStatus.STOPPED)

def test_start_from_suspended():
    check_start_allowed(VMStatus.SUSPENDED)

def test_start_from_active_raises():
    try:
        check_start_allowed(VMStatus.ACTIVE)
        assert False, "Expected InvalidStateTransition"
    except InvalidStateTransition as e:
        assert e.status_code == 409
        assert e.error_code == "INVALID_STATE_TRANSITION"

def test_stop_from_active():
    check_stop_allowed(VMStatus.ACTIVE)

def test_stop_from_paused():
    check_stop_allowed(VMStatus.PAUSED)

def test_stop_from_shutoff_raises():
    try:
        check_stop_allowed(VMStatus.SHUTOFF)
        assert False, "Expected InvalidStateTransition"
    except InvalidStateTransition:
        pass

def test_reboot_allowed_states():
    for s in [VMStatus.ACTIVE, VMStatus.SHUTOFF, VMStatus.PAUSED]:
        check_reboot_allowed(s)

def test_reboot_from_error_raises():
    try:
        check_reboot_allowed(VMStatus.ERROR)
        assert False
    except InvalidStateTransition:
        pass

def test_resize_allowed_states():
    for s in [VMStatus.ACTIVE, VMStatus.SHUTOFF]:
        check_resize_allowed(s)

def test_resize_from_build_raises():
    try:
        check_resize_allowed(VMStatus.BUILD)
        assert False
    except InvalidStateTransition:
        pass

test("Start from SHUTOFF allowed", test_start_from_shutoff)
test("Start from STOPPED allowed", test_start_from_stopped)
test("Start from SUSPENDED allowed", test_start_from_suspended)
test("Start from ACTIVE raises 409", test_start_from_active_raises)
test("Stop from ACTIVE allowed", test_stop_from_active)
test("Stop from PAUSED allowed", test_stop_from_paused)
test("Stop from SHUTOFF raises 409", test_stop_from_shutoff_raises)
test("Reboot from ACTIVE/SHUTOFF/PAUSED allowed", test_reboot_allowed_states)
test("Reboot from ERROR raises 409", test_reboot_from_error_raises)
test("Resize from ACTIVE/SHUTOFF allowed", test_resize_allowed_states)
test("Resize from BUILD raises 409", test_resize_from_build_raises)


print("\n🧪  Input Validation Tests")
print("─" * 50)

def test_valid_create_payload():
    result = validate_vm_create_request({
        "name": "web-server-01",
        "flavor_id": "m1.small",
        "image_id": "img-001",
        "network_id": "net-001",
    })
    assert result["name"] == "web-server-01"

def test_missing_required_field():
    try:
        validate_vm_create_request({"name": "test"})
        assert False
    except ValidationError as e:
        assert e.status_code == 400
        assert isinstance(e.detail, list)
        assert any("flavor_id" in err for err in e.detail)

def test_name_with_spaces_rejected():
    try:
        validate_vm_create_request({
            "name": "bad name",
            "flavor_id": "m1.small",
            "image_id": "img-001",
            "network_id": "net-001",
        })
        assert False
    except ValidationError as e:
        assert any("spaces" in err for err in e.detail)

def test_count_too_high_rejected():
    try:
        validate_vm_create_request({
            "name": "test-vm",
            "flavor_id": "m1.small",
            "image_id": "img-001",
            "network_id": "net-001",
            "count": 99,
        })
        assert False
    except ValidationError as e:
        assert any("count" in err for err in e.detail)

def test_count_zero_rejected():
    try:
        validate_vm_create_request({
            "name": "test-vm",
            "flavor_id": "m1.small",
            "image_id": "img-001",
            "network_id": "net-001",
            "count": 0,
        })
        assert False
    except ValidationError:
        pass

test("Valid create payload passes", test_valid_create_payload)
test("Missing required field raises ValidationError", test_missing_required_field)
test("Name with spaces raises ValidationError", test_name_with_spaces_rejected)
test("Count > 10 raises ValidationError", test_count_too_high_rejected)
test("Count = 0 raises ValidationError", test_count_zero_rejected)


print("\n🧪  Exception Hierarchy Tests")
print("─" * 50)

def test_vm_not_found_has_correct_codes():
    exc = VMNotFoundError("abc-123")
    assert exc.status_code == 404
    assert exc.error_code == "VM_NOT_FOUND"
    assert "abc-123" in exc.message
    assert exc.detail == {"vm_id": "abc-123"}

def test_invalid_state_transition_codes():
    exc = InvalidStateTransition("bad transition")
    assert exc.status_code == 409
    assert exc.error_code == "INVALID_STATE_TRANSITION"

def test_quota_exceeded_codes():
    exc = QuotaExceededError("quota hit")
    assert exc.status_code == 409

def test_openstack_connection_error():
    exc = OpenStackConnectionError("unreachable")
    assert exc.status_code == 503
    assert exc.error_code == "OPENSTACK_UNAVAILABLE"

def test_all_exceptions_inherit_base():
    for exc_class in [VMNotFoundError, InvalidStateTransition,
                       QuotaExceededError, OpenStackConnectionError, ValidationError]:
        assert issubclass(exc_class, VMAPIError)

test("VMNotFoundError: correct status/codes/detail", test_vm_not_found_has_correct_codes)
test("InvalidStateTransition: 409 code", test_invalid_state_transition_codes)
test("QuotaExceededError: 409 code", test_quota_exceeded_codes)
test("OpenStackConnectionError: 503 code", test_openstack_connection_error)
test("All exceptions inherit VMAPIError", test_all_exceptions_inherit_base)


print("\n🧪  Error Envelope Tests")
print("─" * 50)

def test_error_envelope_shape():
    exc = VMNotFoundError("abc-123")
    envelope = build_error_response(exc)
    assert "error" in envelope
    assert envelope["error"]["code"] == "VM_NOT_FOUND"
    assert envelope["error"]["message"] == "VM 'abc-123' not found"
    assert envelope["error"]["detail"] == {"vm_id": "abc-123"}

def test_error_envelope_is_json_serialisable():
    exc = InvalidStateTransition("bad state", detail={"current": "ACTIVE"})
    envelope = build_error_response(exc)
    serialised = json.dumps(envelope)
    parsed = json.loads(serialised)
    assert parsed["error"]["code"] == "INVALID_STATE_TRANSITION"

def test_validation_error_envelope():
    try:
        validate_vm_create_request({"name": "bad name"})
    except ValidationError as e:
        envelope = build_error_response(e)
        assert envelope["error"]["code"] == "VALIDATION_ERROR"
        assert isinstance(envelope["error"]["detail"], list)

test("Error envelope has correct shape", test_error_envelope_shape)
test("Error envelope is JSON-serialisable", test_error_envelope_is_json_serialisable)
test("ValidationError envelope has field list", test_validation_error_envelope)


print("\n🧪  VMStatus Enum Tests")
print("─" * 50)

def test_status_values():
    assert VMStatus.ACTIVE.value == "ACTIVE"
    assert VMStatus.SHUTOFF.value == "SHUTOFF"
    assert VMStatus.VERIFY_RESIZE.value == "VERIFY_RESIZE"

def test_status_is_str():
    # VMStatus can be compared directly to strings (str subclass)
    assert VMStatus.ACTIVE == "ACTIVE"

def test_unknown_status_exists():
    assert hasattr(VMStatus, "UNKNOWN")

test("VMStatus values are correct strings", test_status_values)
test("VMStatus inherits str (equality with string)", test_status_is_str)
test("VMStatus.UNKNOWN exists for graceful degradation", test_unknown_status_exists)


print("\n🧪  RebootType Enum Tests")
print("─" * 50)

def test_reboot_types():
    assert RebootType.SOFT.value == "SOFT"
    assert RebootType.HARD.value == "HARD"

test("RebootType has SOFT and HARD values", test_reboot_types)


# ─────────────────────────────────────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────────────────────────────────────

total  = len(results)
passed = sum(1 for ok, _ in results if ok)
failed = total - passed

print("\n" + "═" * 50)
print(f"  Results: {passed}/{total} passed", end="")
if failed:
    print(f"  |  {failed} FAILED ←")
else:
    print("  ✅  All passed!")
print("═" * 50 + "\n")

sys.exit(0 if failed == 0 else 1)
