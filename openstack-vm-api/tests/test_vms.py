"""
VM lifecycle endpoint tests.
All tests use the MockVMService — no real OpenStack required.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FAKE_VM_ID, FAKE_VM_NAME


class TestAuthentication:
    """Auth guard tests."""

    def test_missing_api_key_returns_401(self, client: TestClient):
        response = client.get("/api/v1/vms")
        assert response.status_code == 401

    def test_invalid_api_key_returns_401(self, client: TestClient):
        response = client.get("/api/v1/vms", headers={"X-API-Key": "bad-key"})
        assert response.status_code == 401

    def test_valid_api_key_is_accepted(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/vms", headers=auth_headers)
        assert response.status_code == 200


class TestListVMs:
    def test_returns_paginated_list(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/vms", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["total"] == 1
        assert data["items"][0]["id"] == FAKE_VM_ID

    def test_pagination_params(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/vms?limit=10&offset=0", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["limit"] == 10
        assert data["offset"] == 0

    def test_invalid_limit_rejected(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/vms?limit=999", headers=auth_headers)
        assert response.status_code == 422


class TestGetVM:
    def test_get_existing_vm(self, client: TestClient, auth_headers):
        response = client.get(f"/api/v1/vms/{FAKE_VM_ID}", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == FAKE_VM_ID
        assert data["name"] == FAKE_VM_NAME

    def test_get_nonexistent_vm_returns_404(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/vms/nonexistent-id", headers=auth_headers)
        assert response.status_code == 404
        error = response.json()["error"]
        assert error["code"] == "VM_NOT_FOUND"


class TestCreateVM:
    VALID_PAYLOAD = {
        "name": "test-vm-01",
        "flavor_id": "m1.small",
        "image_id": "img-001",
        "network_id": "net-001",
    }

    def test_create_vm_returns_201(self, client: TestClient, auth_headers):
        response = client.post("/api/v1/vms", json=self.VALID_PAYLOAD, headers=auth_headers)
        assert response.status_code == 201
        data = response.json()
        assert "id" in data

    def test_create_vm_name_with_spaces_rejected(self, client: TestClient, auth_headers):
        payload = {**self.VALID_PAYLOAD, "name": "bad name with spaces"}
        response = client.post("/api/v1/vms", json=payload, headers=auth_headers)
        assert response.status_code == 422

    def test_create_vm_count_too_high_rejected(self, client: TestClient, auth_headers):
        payload = {**self.VALID_PAYLOAD, "count": 99}
        response = client.post("/api/v1/vms", json=payload, headers=auth_headers)
        assert response.status_code == 422

    def test_create_vm_missing_required_fields(self, client: TestClient, auth_headers):
        response = client.post("/api/v1/vms", json={"name": "test"}, headers=auth_headers)
        assert response.status_code == 422


class TestDeleteVM:
    def test_delete_returns_202(self, client: TestClient, auth_headers):
        response = client.delete(f"/api/v1/vms/{FAKE_VM_ID}", headers=auth_headers)
        assert response.status_code == 202
        data = response.json()
        assert data["action"] == "delete"
        assert data["vm_id"] == FAKE_VM_ID


class TestPowerActions:
    def test_start_returns_202(self, client: TestClient, auth_headers):
        response = client.post(f"/api/v1/vms/{FAKE_VM_ID}/start", headers=auth_headers)
        assert response.status_code == 202
        assert response.json()["action"] == "start"

    def test_stop_returns_202(self, client: TestClient, auth_headers):
        response = client.post(f"/api/v1/vms/{FAKE_VM_ID}/stop", headers=auth_headers)
        assert response.status_code == 202
        assert response.json()["action"] == "stop"

    def test_reboot_soft_default(self, client: TestClient, auth_headers):
        response = client.post(
            f"/api/v1/vms/{FAKE_VM_ID}/reboot",
            json={},
            headers=auth_headers,
        )
        assert response.status_code == 202
        assert response.json()["action"] == "reboot"

    def test_reboot_invalid_type_rejected(self, client: TestClient, auth_headers):
        response = client.post(
            f"/api/v1/vms/{FAKE_VM_ID}/reboot",
            json={"reboot_type": "INVALID"},
            headers=auth_headers,
        )
        assert response.status_code == 422


class TestResize:
    def test_resize_initiation(self, client: TestClient, auth_headers):
        response = client.post(
            f"/api/v1/vms/{FAKE_VM_ID}/resize",
            json={"flavor_id": "m1.large"},
            headers=auth_headers,
        )
        assert response.status_code == 202
        assert response.json()["action"] == "resize"

    def test_resize_confirm(self, client: TestClient, auth_headers):
        response = client.post(f"/api/v1/vms/{FAKE_VM_ID}/resize/confirm", headers=auth_headers)
        assert response.status_code == 202
        assert response.json()["action"] == "resize_confirm"

    def test_resize_revert(self, client: TestClient, auth_headers):
        response = client.post(f"/api/v1/vms/{FAKE_VM_ID}/resize/revert", headers=auth_headers)
        assert response.status_code == 202
        assert response.json()["action"] == "resize_revert"


class TestSnapshot:
    def test_snapshot_returns_202(self, client: TestClient, auth_headers):
        response = client.post(
            f"/api/v1/vms/{FAKE_VM_ID}/snapshot",
            json={"snapshot_name": "my-snap"},
            headers=auth_headers,
        )
        assert response.status_code == 202
        data = response.json()
        assert data["name"] == "my-snap"
        assert data["status"] == "queued"


class TestConsole:
    def test_get_console_url(self, client: TestClient, auth_headers):
        response = client.post(f"/api/v1/vms/{FAKE_VM_ID}/console", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert "url" in data
        assert data["console_type"] == "novnc"


class TestMetadata:
    def test_update_metadata(self, client: TestClient, auth_headers):
        response = client.patch(
            f"/api/v1/vms/{FAKE_VM_ID}/metadata",
            json={"metadata": {"env": "prod", "team": "platform"}},
            headers=auth_headers,
        )
        assert response.status_code == 200


class TestCatalog:
    def test_list_flavors(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/flavors", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["id"] == "m1.small"

    def test_list_images(self, client: TestClient, auth_headers):
        response = client.get("/api/v1/images", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data[0]["name"] == "Ubuntu 22.04"


class TestHealth:
    def test_liveness(self, client: TestClient):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_readiness_ok(self, client: TestClient):
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json()["openstack_connected"] is True
