"""
VM Lifecycle Router
===================
All endpoints follow REST conventions:

    GET    /vms                → list
    POST   /vms                → create
    GET    /vms/{id}           → get detail
    DELETE /vms/{id}           → delete
    POST   /vms/{id}/start     → power on
    POST   /vms/{id}/stop      → power off
    POST   /vms/{id}/reboot    → reboot
    POST   /vms/{id}/resize    → initiate resize
    POST   /vms/{id}/resize/confirm  → confirm resize
    POST   /vms/{id}/resize/revert   → revert resize
    POST   /vms/{id}/snapshot  → create image snapshot
    GET    /vms/{id}/console   → get console URL
    PATCH  /vms/{id}/metadata  → update metadata tags
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.dependencies import get_vm_service
from app.middleware.auth import verify_api_key
from app.models.schemas import (
    ActionResponse,
    ConsoleResponse,
    PaginatedVMs,
    SnapshotResponse,
    VMConsoleRequest,
    VMCreateRequest,
    VMDetail,
    VMMetadataUpdateRequest,
    VMRebootRequest,
    VMResizeRequest,
    VMSnapshotRequest,
    VMStatus,
)
from app.services.openstack_service import VMService

router = APIRouter(
    prefix="/vms",
    tags=["VM Lifecycle"],
    dependencies=[Depends(verify_api_key)],
)

# ── Type alias for injected service ──────────────────────────────────────────
ServiceDep = Annotated[VMService, Depends(get_vm_service)]


# ── List VMs ──────────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=PaginatedVMs,
    summary="List VMs",
    description="Returns a paginated list of VMs. Optionally filter by status or name substring.",
)
async def list_vms(
    svc: ServiceDep,
    status: VMStatus | None = Query(None, description="Filter by VM status"),
    name: str | None = Query(None, description="Filter by name (substring match)"),
    limit: int = Query(50, ge=1, le=200, description="Max results per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
):
    vms, total = svc.list_vms(
        status=status.value if status else None,
        name=name,
        limit=limit,
        offset=offset,
    )
    return PaginatedVMs(items=vms, total=total, limit=limit, offset=offset)


# ── Create VM ─────────────────────────────────────────────────────────────────

@router.post(
    "",
    response_model=VMDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create VM",
    description=(
        "Provision a new VM. Blocks until Nova reports ACTIVE (or ERROR). "
        "For bulk creation set `count` > 1 — returns the first VM; "
        "all VMs are created but only the primary is returned in this PoC."
    ),
)
async def create_vm(svc: ServiceDep, payload: VMCreateRequest):
    return svc.create_vm(
        name=payload.name,
        flavor_id=payload.flavor_id,
        image_id=payload.image_id,
        network_id=payload.network_id,
        key_name=payload.key_name,
        security_groups=payload.security_groups,
        user_data=payload.user_data,
        metadata=payload.metadata,
        availability_zone=payload.availability_zone,
    )


# ── Get VM detail ─────────────────────────────────────────────────────────────

@router.get(
    "/{vm_id}",
    response_model=VMDetail,
    summary="Get VM detail",
)
async def get_vm(svc: ServiceDep, vm_id: str):
    return svc.get_vm(vm_id)


# ── Delete VM ─────────────────────────────────────────────────────────────────

@router.delete(
    "/{vm_id}",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Delete VM",
    description="Initiates asynchronous VM deletion. Nova handles the actual teardown.",
)
async def delete_vm(svc: ServiceDep, vm_id: str):
    return svc.delete_vm(vm_id)


# ── Power: Start ──────────────────────────────────────────────────────────────

@router.post(
    "/{vm_id}/start",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start VM",
    description="Starts a stopped/shutoff VM. Returns 409 if VM is already running.",
)
async def start_vm(svc: ServiceDep, vm_id: str):
    return svc.start_vm(vm_id)


# ── Power: Stop ───────────────────────────────────────────────────────────────

@router.post(
    "/{vm_id}/stop",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Stop VM",
    description="Gracefully shuts down an ACTIVE VM.",
)
async def stop_vm(svc: ServiceDep, vm_id: str):
    return svc.stop_vm(vm_id)


# ── Reboot ────────────────────────────────────────────────────────────────────

@router.post(
    "/{vm_id}/reboot",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Reboot VM",
    description="Soft (graceful) or Hard (force) reboot.",
)
async def reboot_vm(svc: ServiceDep, vm_id: str, payload: VMRebootRequest = VMRebootRequest()):
    return svc.reboot_vm(vm_id, reboot_type=payload.reboot_type.value)


# ── Resize ────────────────────────────────────────────────────────────────────

@router.post(
    "/{vm_id}/resize",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Resize VM",
    description=(
        "Changes the flavor (CPU/RAM/disk). "
        "Nova migrates the VM; it enters VERIFY_RESIZE state. "
        "Call POST /vms/{id}/resize/confirm to finalise or /revert to rollback."
    ),
)
async def resize_vm(svc: ServiceDep, vm_id: str, payload: VMResizeRequest):
    return svc.resize_vm(vm_id, payload.flavor_id)


@router.post(
    "/{vm_id}/resize/confirm",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Confirm resize",
)
async def confirm_resize(svc: ServiceDep, vm_id: str):
    return svc.confirm_resize(vm_id)


@router.post(
    "/{vm_id}/resize/revert",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Revert resize",
)
async def revert_resize(svc: ServiceDep, vm_id: str):
    return svc.revert_resize(vm_id)


# ── Snapshot ──────────────────────────────────────────────────────────────────

@router.post(
    "/{vm_id}/snapshot",
    response_model=SnapshotResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create VM snapshot",
    description="Creates a Glance image from the running VM's disk. Async operation.",
)
async def create_snapshot(svc: ServiceDep, vm_id: str, payload: VMSnapshotRequest):
    return svc.create_snapshot(vm_id, payload.snapshot_name, payload.metadata)


# ── Console ───────────────────────────────────────────────────────────────────

@router.post(
    "/{vm_id}/console",
    response_model=ConsoleResponse,
    summary="Get console URL",
    description="Returns a time-limited browser console URL (noVNC by default).",
)
async def get_console(svc: ServiceDep, vm_id: str, payload: VMConsoleRequest = VMConsoleRequest()):
    return svc.get_console(vm_id, console_type=payload.console_type)


# ── Metadata ──────────────────────────────────────────────────────────────────

@router.patch(
    "/{vm_id}/metadata",
    response_model=VMDetail,
    summary="Update VM metadata",
    description="Merges the provided key-value pairs into the VM's existing metadata.",
)
async def update_metadata(svc: ServiceDep, vm_id: str, payload: VMMetadataUpdateRequest):
    return svc.update_metadata(vm_id, payload.metadata)
