"""
Supporting routers for flavors and images — read-only reference data.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.dependencies import get_vm_service
from app.middleware.auth import verify_api_key
from app.models.schemas import FlavorSummary, ImageSummary
from app.services.openstack_service import VMService

# ── Flavors ───────────────────────────────────────────────────────────────────

flavors_router = APIRouter(
    prefix="/flavors",
    tags=["Reference Data"],
    dependencies=[Depends(verify_api_key)],
)

ServiceDep = Annotated[VMService, Depends(get_vm_service)]


@flavors_router.get(
    "",
    response_model=list[FlavorSummary],
    summary="List available flavors",
    description="Returns all public Nova flavors. Use flavor IDs when creating VMs.",
)
async def list_flavors(svc: ServiceDep):
    return svc.list_flavors()


# ── Images ────────────────────────────────────────────────────────────────────

images_router = APIRouter(
    prefix="/images",
    tags=["Reference Data"],
    dependencies=[Depends(verify_api_key)],
)


@images_router.get(
    "",
    response_model=list[ImageSummary],
    summary="List available images",
    description="Returns Glance images. Filter by name to find a specific OS image.",
)
async def list_images(
    svc: ServiceDep,
    name: str | None = Query(None, description="Filter by image name"),
):
    return svc.list_images(name=name)
