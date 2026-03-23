"""
Health & Readiness endpoints.

GET /health        → liveness probe (always returns 200 if process is alive)
GET /health/ready  → readiness probe (checks OpenStack connectivity)

These are excluded from auth so Kubernetes/LB probes work without credentials.
"""

from __future__ import annotations

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.models.schemas import HealthResponse
from app.services.openstack_service import vm_service

router = APIRouter(tags=["Health"])
settings = get_settings()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness check",
    description="Returns 200 if the application process is running.",
)
async def health_live():
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        environment=settings.environment,
        openstack_connected=True,   # liveness doesn't check deps
        checks={"process": "ok"},
    )


@router.get(
    "/health/ready",
    summary="Readiness check",
    description="Returns 200 only if the API can reach OpenStack. Use as k8s readinessProbe.",
)
async def health_ready():
    os_ok = vm_service.check_connectivity()
    checks = {
        "openstack": "ok" if os_ok else "unreachable",
        "process":   "ok",
    }
    http_status = status.HTTP_200_OK if os_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        status_code=http_status,
        content=HealthResponse(
            status="ok" if os_ok else "degraded",
            version=settings.app_version,
            environment=settings.environment,
            openstack_connected=os_ok,
            checks=checks,
        ).model_dump(),
    )
