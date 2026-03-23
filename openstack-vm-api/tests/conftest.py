"""
pytest fixtures shared across all tests.

Key pattern: we override the get_vm_service dependency with a MockVMService
so tests NEVER touch a real OpenStack cluster.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.dependencies import get_vm_service
from app.main import create_app
from app.models.schemas import (
    ActionResponse,
    FlavorSummary,
    ImageSummary,
    NetworkAddress,
    SnapshotResponse,
    VMDetail,
    VMStatus,
    VMSummary,
)

# ── Fake data ─────────────────────────────────────────────────────────────────

FAKE_VM_ID   = "aaaaaaaa-0000-0000-0000-000000000001"
FAKE_VM_NAME = "test-vm-01"

FAKE_VM_SUMMARY = VMSummary(
    id=FAKE_VM_ID,
    name=FAKE_VM_NAME,
    status=VMStatus.ACTIVE,
    flavor_id="m1.small",
    image_id="img-001",
    created_at="2024-01-01T00:00:00Z",
    addresses=[NetworkAddress(network="public", ip_address="10.0.0.1", ip_version=4)],
    metadata={"env": "test"},
)

FAKE_VM_DETAIL = VMDetail(
    **FAKE_VM_SUMMARY.model_dump(),
    key_name="test-keypair",
    availability_zone="nova",
    security_groups=["default"],
)

FAKE_FLAVOR = FlavorSummary(id="m1.small", name="m1.small", vcpus=1, ram_mb=2048, disk_gb=20)
FAKE_IMAGE  = ImageSummary(
    id="img-001", name="Ubuntu 22.04", status="active",
    min_disk_gb=10, min_ram_mb=512, created_at="2024-01-01T00:00:00Z",
)


# ── Mock service ──────────────────────────────────────────────────────────────

class MockVMService:
    """In-memory stub — mimics VMService interface without any network calls."""

    def list_vms(self, **kwargs):
        return [FAKE_VM_SUMMARY], 1

    def get_vm(self, vm_id: str):
        if vm_id != FAKE_VM_ID:
            from app.utils.exceptions import VMNotFoundError
            raise VMNotFoundError(vm_id)
        return FAKE_VM_DETAIL

    def create_vm(self, **kwargs):
        return FAKE_VM_DETAIL

    def delete_vm(self, vm_id: str):
        return ActionResponse(vm_id=vm_id, action="delete", message="VM deletion initiated")

    def start_vm(self, vm_id: str):
        return ActionResponse(vm_id=vm_id, action="start", message="VM start initiated")

    def stop_vm(self, vm_id: str):
        return ActionResponse(vm_id=vm_id, action="stop", message="VM stop initiated")

    def reboot_vm(self, vm_id: str, reboot_type: str = "SOFT"):
        return ActionResponse(vm_id=vm_id, action="reboot", message="Reboot initiated")

    def resize_vm(self, vm_id: str, flavor_id: str):
        return ActionResponse(vm_id=vm_id, action="resize", message="Resize initiated — confirm with POST /vms/{id}/resize/confirm")

    def confirm_resize(self, vm_id: str):
        return ActionResponse(vm_id=vm_id, action="resize_confirm", message="Resize confirmed")

    def revert_resize(self, vm_id: str):
        return ActionResponse(vm_id=vm_id, action="resize_revert", message="Resize reverted")

    def create_snapshot(self, vm_id: str, snapshot_name: str, metadata=None):
        return SnapshotResponse(image_id="snap-001", name=snapshot_name, status="queued")

    def get_console(self, vm_id: str, console_type: str = "novnc"):
        from app.models.schemas import ConsoleResponse
        return ConsoleResponse(url="https://console.example.com/vnc", console_type=console_type)

    def update_metadata(self, vm_id: str, metadata: dict):
        return FAKE_VM_DETAIL

    def list_flavors(self):
        return [FAKE_FLAVOR]

    def list_images(self, name=None):
        return [FAKE_IMAGE]

    def check_connectivity(self):
        return True


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def test_settings():
    return get_settings()


@pytest.fixture
def mock_service():
    return MockVMService()


@pytest.fixture
def client(mock_service):
    """TestClient with the OpenStack service mocked out."""
    app = create_app()
    app.dependency_overrides[get_vm_service] = lambda: mock_service
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth_headers():
    settings = get_settings()
    return {settings.api_key_header: settings.api_keys_list[0]}
