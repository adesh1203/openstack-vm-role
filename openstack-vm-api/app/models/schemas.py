"""
Pydantic models for request bodies and API responses.
All public-facing shapes live here — keeps routers thin.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


# ── Enums ─────────────────────────────────────────────────────────────────────

class VMStatus(str, Enum):
    ACTIVE      = "ACTIVE"
    STOPPED     = "STOPPED"
    SHUTOFF     = "SHUTOFF"
    PAUSED      = "PAUSED"
    SUSPENDED   = "SUSPENDED"
    ERROR       = "ERROR"
    BUILD       = "BUILD"
    BUILDING    = "BUILDING"
    RESIZE      = "RESIZE"
    VERIFY_RESIZE = "VERIFY_RESIZE"
    DELETED     = "DELETED"
    UNKNOWN     = "UNKNOWN"


class RebootType(str, Enum):
    SOFT = "SOFT"   # graceful OS-level reboot
    HARD = "HARD"   # power-cycle equivalent


class PowerAction(str, Enum):
    START = "start"
    STOP  = "stop"


# ── Request Models ────────────────────────────────────────────────────────────

class VMCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Human-readable VM name")
    flavor_id: str = Field(..., description="OpenStack flavor ID (e.g. m1.small)")
    image_id: str  = Field(..., description="OpenStack image ID (Glance UUID)")
    network_id: str = Field(..., description="Neutron network ID to attach")
    key_name: str | None = Field(None, description="SSH keypair name injected at boot")
    security_groups: list[str] = Field(default_factory=lambda: ["default"])
    user_data: str | None = Field(None, description="Base64-encoded cloud-init user data")
    metadata: dict[str, str] = Field(default_factory=dict, description="Arbitrary key-value tags")
    availability_zone: str | None = Field(None, description="Nova availability zone")
    count: int = Field(1, ge=1, le=10, description="Number of identical VMs to create (max 10)")

    @field_validator("name")
    @classmethod
    def name_no_spaces(cls, v: str) -> str:
        if " " in v:
            raise ValueError("VM name must not contain spaces")
        return v

    model_config = {
        "json_schema_extra": {
            "example": {
                "name": "web-server-01",
                "flavor_id": "m1.small",
                "image_id": "7a3f8b2c-1234-5678-abcd-ef0123456789",
                "network_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
                "key_name": "my-keypair",
                "security_groups": ["default", "web-sg"],
                "metadata": {"env": "staging", "team": "platform"},
            }
        }
    }


class VMResizeRequest(BaseModel):
    flavor_id: str = Field(..., description="Target flavor ID to resize to")

    model_config = {
        "json_schema_extra": {"example": {"flavor_id": "m1.large"}}
    }


class VMSnapshotRequest(BaseModel):
    snapshot_name: str = Field(..., min_length=1, max_length=255)
    metadata: dict[str, str] = Field(default_factory=dict)

    model_config = {
        "json_schema_extra": {
            "example": {"snapshot_name": "web-server-01-snapshot-2024"}
        }
    }


class VMRebootRequest(BaseModel):
    reboot_type: RebootType = Field(RebootType.SOFT, description="SOFT=graceful, HARD=force")


class VMConsoleRequest(BaseModel):
    console_type: str = Field("novnc", description="Console type: novnc | xvpvnc | spice-html5")


class VMMetadataUpdateRequest(BaseModel):
    metadata: dict[str, str] = Field(..., description="Metadata key-value pairs to merge/update")


# ── Response Models ───────────────────────────────────────────────────────────

class NetworkAddress(BaseModel):
    network: str
    ip_address: str
    ip_version: int
    mac_address: str | None = None


class VMSummary(BaseModel):
    """Lightweight VM representation for list responses."""
    id: str
    name: str
    status: VMStatus
    flavor_id: str
    image_id: str
    created_at: str
    updated_at: str | None = None
    addresses: list[NetworkAddress] = []
    metadata: dict[str, str] = {}

    model_config = {"from_attributes": True}


class VMDetail(VMSummary):
    """Full VM representation returned on create/get."""
    key_name: str | None = None
    availability_zone: str | None = None
    host_id: str | None = None
    security_groups: list[str] = []
    task_state: str | None = None
    power_state: int | None = None
    console_url: str | None = None


class FlavorSummary(BaseModel):
    id: str
    name: str
    vcpus: int
    ram_mb: int
    disk_gb: int
    is_public: bool = True


class ImageSummary(BaseModel):
    id: str
    name: str
    status: str
    min_disk_gb: int
    min_ram_mb: int
    size_bytes: int | None = None
    created_at: str


class SnapshotResponse(BaseModel):
    image_id: str
    name: str
    status: str


class ConsoleResponse(BaseModel):
    url: str
    console_type: str


class ActionResponse(BaseModel):
    """Generic acknowledgement for async operations."""
    vm_id: str
    action: str
    status: str = "accepted"
    message: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    detail: Any | None = None


class PaginatedVMs(BaseModel):
    items: list[VMSummary]
    total: int
    limit: int
    offset: int


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    openstack_connected: bool
    checks: dict[str, str]
