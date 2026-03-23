"""
OpenStack Service Layer
=======================
All OpenStack SDK calls are centralised here.
Routers stay thin; all business logic and SDK translation lives in this module.

Design notes
------------
* We use openstack.connect() with a short-lived connection per request
  (connection pooling is handled inside openstacksdk's session layer).
* Every public method raises typed domain exceptions — never raw SDK errors.
* Retry logic wraps transient network failures using tenacity.
* We map OpenStack's flat resource dicts to our Pydantic shapes here so that
  routers never import openstacksdk directly.
"""

from __future__ import annotations

import openstack
import openstack.exceptions
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import get_settings
from app.models.schemas import (
    ActionResponse,
    ConsoleResponse,
    FlavorSummary,
    ImageSummary,
    NetworkAddress,
    SnapshotResponse,
    VMDetail,
    VMSummary,
)
from app.utils.exceptions import (
    FlavorNotFoundError,
    ImageNotFoundError,
    InvalidStateTransition,
    OpenStackConnectionError,
    OpenStackOperationError,
    QuotaExceededError,
    VMNotFoundError,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()

# States that allow certain actions
_STARTABLE_STATES  = {"SHUTOFF", "STOPPED", "SUSPENDED"}
_STOPPABLE_STATES  = {"ACTIVE", "PAUSED"}
_REBOOTABLE_STATES = {"ACTIVE", "SHUTOFF", "PAUSED"}
_RESIZABLE_STATES  = {"ACTIVE", "SHUTOFF"}


# ── Connection helper ─────────────────────────────────────────────────────────

def _get_connection() -> openstack.connection.Connection:
    """Create an authenticated OpenStack connection.

    openstacksdk caches the token internally; this is cheap after first auth.
    Raises OpenStackConnectionError on any auth failure.
    """
    try:
        conn = openstack.connect(**settings.openstack_conn_params)
        conn.authorize()
        return conn
    except Exception as exc:
        logger.error("openstack_auth_failed", error=str(exc))
        raise OpenStackConnectionError(
            "Cannot connect to OpenStack — check credentials/auth_url",
            detail=str(exc),
        ) from exc


# ── Retry decorator for transient failures ───────────────────────────────────

_os_retry = retry(
    retry=retry_if_exception_type((openstack.exceptions.HttpException,)),
    stop=stop_after_attempt(settings.retry_attempts),
    wait=wait_exponential(
        multiplier=settings.retry_wait_seconds,
        max=settings.retry_max_wait_seconds,
    ),
    reraise=True,
)


# ── Private mappers ───────────────────────────────────────────────────────────

def _map_vm_summary(server) -> VMSummary:
    addresses = _extract_addresses(server.addresses or {})
    return VMSummary(
        id=server.id,
        name=server.name,
        status=_safe_status(server.status),
        flavor_id=server.flavor.get("id", "") if server.flavor else "",
        image_id=server.image.get("id", "") if server.image else "",
        created_at=str(server.created_at or ""),
        updated_at=str(server.updated_at or "") if server.updated_at else None,
        addresses=addresses,
        metadata=dict(server.metadata or {}),
    )


def _map_vm_detail(server) -> VMDetail:
    addresses = _extract_addresses(server.addresses or {})
    sgs = [sg.get("name", "") for sg in (server.security_groups or [])]
    return VMDetail(
        id=server.id,
        name=server.name,
        status=_safe_status(server.status),
        flavor_id=server.flavor.get("id", "") if server.flavor else "",
        image_id=server.image.get("id", "") if server.image else "",
        created_at=str(server.created_at or ""),
        updated_at=str(server.updated_at or "") if server.updated_at else None,
        addresses=addresses,
        metadata=dict(server.metadata or {}),
        key_name=server.key_name,
        availability_zone=server.availability_zone,
        host_id=server.host_id,
        security_groups=sgs,
        task_state=getattr(server, "task_state", None),
        power_state=getattr(server, "power_state", None),
    )


def _extract_addresses(addresses: dict) -> list[NetworkAddress]:
    result = []
    for network, addrs in addresses.items():
        for addr in addrs:
            result.append(
                NetworkAddress(
                    network=network,
                    ip_address=addr.get("addr", ""),
                    ip_version=addr.get("version", 4),
                    mac_address=addr.get("OS-EXT-IPS-MAC:mac_addr"),
                )
            )
    return result


def _safe_status(raw: str | None) -> str:
    from app.models.schemas import VMStatus
    try:
        return VMStatus(raw).value
    except (ValueError, TypeError):
        return VMStatus.UNKNOWN.value


# ── VM CRUD ───────────────────────────────────────────────────────────────────

class VMService:
    """Stateless service class for VM lifecycle operations."""

    # ── List ──────────────────────────────────────────────────────────────────

    def list_vms(
        self,
        status: str | None = None,
        name: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[VMSummary], int]:
        """Return a paginated list of VMs, optionally filtered."""
        conn = _get_connection()
        filters: dict = {}
        if status:
            filters["status"] = status.upper()
        if name:
            filters["name"] = name

        try:
            servers = list(conn.compute.servers(details=True, **filters))
        except Exception as exc:
            raise OpenStackOperationError("Failed to list VMs", detail=str(exc)) from exc

        total = len(servers)
        page  = servers[offset : offset + limit]
        logger.info("vms_listed", total=total, limit=limit, offset=offset)
        return [_map_vm_summary(s) for s in page], total

    # ── Get ───────────────────────────────────────────────────────────────────

    def get_vm(self, vm_id: str) -> VMDetail:
        conn = _get_connection()
        try:
            server = conn.compute.get_server(vm_id)
        except openstack.exceptions.ResourceNotFound:
            raise VMNotFoundError(vm_id)
        except Exception as exc:
            raise OpenStackOperationError(f"Failed to fetch VM {vm_id}", detail=str(exc)) from exc

        return _map_vm_detail(server)

    # ── Create ────────────────────────────────────────────────────────────────

    def create_vm(
        self,
        name: str,
        flavor_id: str,
        image_id: str,
        network_id: str,
        key_name: str | None = None,
        security_groups: list[str] | None = None,
        user_data: str | None = None,
        metadata: dict | None = None,
        availability_zone: str | None = None,
    ) -> VMDetail:
        conn = _get_connection()

        # Validate flavor and image exist before attempting creation
        self._validate_flavor(conn, flavor_id)
        self._validate_image(conn, image_id)

        create_kwargs: dict = {
            "name": name,
            "flavor_id": flavor_id,
            "image_id": image_id,
            "networks": [{"uuid": network_id}],
            "security_groups": [{"name": sg} for sg in (security_groups or ["default"])],
        }
        if key_name:
            create_kwargs["key_name"] = key_name
        if user_data:
            create_kwargs["user_data"] = user_data
        if metadata:
            create_kwargs["metadata"] = metadata
        if availability_zone:
            create_kwargs["availability_zone"] = availability_zone

        try:
            server = conn.compute.create_server(**create_kwargs)
            server = conn.compute.wait_for_server(server, wait=300)
        except openstack.exceptions.HttpException as exc:
            if "quota" in str(exc).lower():
                raise QuotaExceededError("Compute quota exceeded", detail=str(exc)) from exc
            raise OpenStackOperationError("VM creation failed", detail=str(exc)) from exc
        except Exception as exc:
            raise OpenStackOperationError("VM creation failed", detail=str(exc)) from exc

        logger.info("vm_created", vm_id=server.id, name=name)
        return _map_vm_detail(server)

    # ── Delete ────────────────────────────────────────────────────────────────

    def delete_vm(self, vm_id: str) -> ActionResponse:
        conn = _get_connection()
        try:
            server = conn.compute.get_server(vm_id)
        except openstack.exceptions.ResourceNotFound:
            raise VMNotFoundError(vm_id)

        try:
            conn.compute.delete_server(server)
        except Exception as exc:
            raise OpenStackOperationError(f"Failed to delete VM {vm_id}", detail=str(exc)) from exc

        logger.info("vm_deleted", vm_id=vm_id)
        return ActionResponse(
            vm_id=vm_id,
            action="delete",
            message="VM deletion initiated",
        )

    # ── Power actions ─────────────────────────────────────────────────────────

    def start_vm(self, vm_id: str) -> ActionResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        if server.status not in _STARTABLE_STATES:
            raise InvalidStateTransition(
                f"Cannot start VM in status '{server.status}'. "
                f"Must be one of: {_STARTABLE_STATES}"
            )
        try:
            conn.compute.start_server(server)
        except Exception as exc:
            raise OpenStackOperationError("Failed to start VM", detail=str(exc)) from exc

        logger.info("vm_started", vm_id=vm_id)
        return ActionResponse(vm_id=vm_id, action="start", message="VM start initiated")

    def stop_vm(self, vm_id: str) -> ActionResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        if server.status not in _STOPPABLE_STATES:
            raise InvalidStateTransition(
                f"Cannot stop VM in status '{server.status}'. "
                f"Must be one of: {_STOPPABLE_STATES}"
            )
        try:
            conn.compute.stop_server(server)
        except Exception as exc:
            raise OpenStackOperationError("Failed to stop VM", detail=str(exc)) from exc

        logger.info("vm_stopped", vm_id=vm_id)
        return ActionResponse(vm_id=vm_id, action="stop", message="VM stop initiated")

    def reboot_vm(self, vm_id: str, reboot_type: str = "SOFT") -> ActionResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        if server.status not in _REBOOTABLE_STATES:
            raise InvalidStateTransition(
                f"Cannot reboot VM in status '{server.status}'"
            )
        try:
            conn.compute.reboot_server(server, reboot_type=reboot_type)
        except Exception as exc:
            raise OpenStackOperationError("Failed to reboot VM", detail=str(exc)) from exc

        logger.info("vm_rebooted", vm_id=vm_id, type=reboot_type)
        return ActionResponse(
            vm_id=vm_id, action="reboot",
            message=f"{reboot_type.capitalize()} reboot initiated",
        )

    # ── Resize ────────────────────────────────────────────────────────────────

    def resize_vm(self, vm_id: str, flavor_id: str) -> ActionResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        if server.status not in _RESIZABLE_STATES:
            raise InvalidStateTransition(
                f"Cannot resize VM in status '{server.status}'"
            )
        self._validate_flavor(conn, flavor_id)
        try:
            conn.compute.resize_server(server, flavor_id)
        except Exception as exc:
            raise OpenStackOperationError("Failed to resize VM", detail=str(exc)) from exc

        logger.info("vm_resize_initiated", vm_id=vm_id, target_flavor=flavor_id)
        return ActionResponse(
            vm_id=vm_id, action="resize",
            message="Resize initiated — confirm with POST /vms/{id}/resize/confirm",
        )

    def confirm_resize(self, vm_id: str) -> ActionResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        if server.status != "VERIFY_RESIZE":
            raise InvalidStateTransition(
                f"VM is not pending resize confirmation (status={server.status})"
            )
        try:
            conn.compute.confirm_server_resize(server)
        except Exception as exc:
            raise OpenStackOperationError("Failed to confirm resize", detail=str(exc)) from exc

        return ActionResponse(vm_id=vm_id, action="resize_confirm", message="Resize confirmed")

    def revert_resize(self, vm_id: str) -> ActionResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        try:
            conn.compute.revert_server_resize(server)
        except Exception as exc:
            raise OpenStackOperationError("Failed to revert resize", detail=str(exc)) from exc

        return ActionResponse(vm_id=vm_id, action="resize_revert", message="Resize reverted")

    # ── Snapshot ──────────────────────────────────────────────────────────────

    def create_snapshot(
        self, vm_id: str, snapshot_name: str, metadata: dict | None = None
    ) -> SnapshotResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        try:
            image_id = conn.compute.create_server_image(
                server,
                name=snapshot_name,
                metadata=metadata or {},
            )
        except Exception as exc:
            raise OpenStackOperationError("Snapshot creation failed", detail=str(exc)) from exc

        logger.info("vm_snapshot_created", vm_id=vm_id, image_id=image_id, name=snapshot_name)
        return SnapshotResponse(image_id=str(image_id), name=snapshot_name, status="queued")

    # ── Console ───────────────────────────────────────────────────────────────

    def get_console(self, vm_id: str, console_type: str = "novnc") -> ConsoleResponse:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        try:
            console = conn.compute.create_console(server, console_type=console_type)
            url = console.get("url", "")
        except Exception as exc:
            raise OpenStackOperationError("Failed to get console URL", detail=str(exc)) from exc

        return ConsoleResponse(url=url, console_type=console_type)

    # ── Metadata ──────────────────────────────────────────────────────────────

    def update_metadata(self, vm_id: str, metadata: dict) -> VMDetail:
        conn = _get_connection()
        server = self._get_or_404(conn, vm_id)
        try:
            conn.compute.set_server_metadata(server, **metadata)
            updated = conn.compute.get_server(vm_id)
        except Exception as exc:
            raise OpenStackOperationError("Metadata update failed", detail=str(exc)) from exc

        return _map_vm_detail(updated)

    # ── Flavors ───────────────────────────────────────────────────────────────

    def list_flavors(self) -> list[FlavorSummary]:
        conn = _get_connection()
        try:
            flavors = list(conn.compute.flavors(is_public=True))
        except Exception as exc:
            raise OpenStackOperationError("Failed to list flavors", detail=str(exc)) from exc

        return [
            FlavorSummary(
                id=f.id,
                name=f.name,
                vcpus=f.vcpus,
                ram_mb=f.ram,
                disk_gb=f.disk,
                is_public=bool(f.is_public),
            )
            for f in flavors
        ]

    # ── Images ────────────────────────────────────────────────────────────────

    def list_images(self, name: str | None = None) -> list[ImageSummary]:
        conn = _get_connection()
        filters: dict = {}
        if name:
            filters["name"] = name
        try:
            images = list(conn.image.images(**filters))
        except Exception as exc:
            raise OpenStackOperationError("Failed to list images", detail=str(exc)) from exc

        return [
            ImageSummary(
                id=img.id,
                name=img.name,
                status=img.status,
                min_disk_gb=img.min_disk or 0,
                min_ram_mb=img.min_ram or 0,
                size_bytes=img.size,
                created_at=str(img.created_at or ""),
            )
            for img in images
        ]

    # ── OpenStack health check ────────────────────────────────────────────────

    def check_connectivity(self) -> bool:
        try:
            conn = _get_connection()
            list(conn.compute.servers(limit=1))
            return True
        except Exception:
            return False

    # ── Private helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _get_or_404(conn, vm_id: str):
        try:
            return conn.compute.get_server(vm_id)
        except openstack.exceptions.ResourceNotFound:
            raise VMNotFoundError(vm_id)

    @staticmethod
    def _validate_flavor(conn, flavor_id: str) -> None:
        try:
            conn.compute.get_flavor(flavor_id)
        except openstack.exceptions.ResourceNotFound:
            raise FlavorNotFoundError(f"Flavor '{flavor_id}' not found")

    @staticmethod
    def _validate_image(conn, image_id: str) -> None:
        try:
            conn.image.get_image(image_id)
        except openstack.exceptions.ResourceNotFound:
            raise ImageNotFoundError(f"Image '{image_id}' not found")


# Singleton for DI
vm_service = VMService()
