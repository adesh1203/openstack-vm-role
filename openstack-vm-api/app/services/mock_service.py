from __future__ import annotations
import asyncio
import json
import uuid
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.db import SessionLocal, VMRecord
from app.models.schemas import (
    ActionResponse, ConsoleResponse, FlavorSummary,
    ImageSummary, NetworkAddress, SnapshotResponse,
    VMDetail, VMSummary,
)
from app.utils.exceptions import InvalidStateTransition, VMNotFoundError
from app.utils.logging import get_logger

logger = get_logger(__name__)

MOCK_FLAVORS = [
    FlavorSummary(id="m1.tiny",   name="m1.tiny",   vcpus=1, ram_mb=512,  disk_gb=1),
    FlavorSummary(id="m1.small",  name="m1.small",  vcpus=1, ram_mb=2048, disk_gb=20),
    FlavorSummary(id="m1.medium", name="m1.medium", vcpus=2, ram_mb=4096, disk_gb=40),
    FlavorSummary(id="m1.large",  name="m1.large",  vcpus=4, ram_mb=8192, disk_gb=80),
]

MOCK_IMAGES = [
    ImageSummary(id="img-ubuntu-2204", name="Ubuntu 22.04", status="active", min_disk_gb=10, min_ram_mb=512, created_at="2024-01-01T00:00:00Z"),
    ImageSummary(id="img-ubuntu-2004", name="Ubuntu 20.04", status="active", min_disk_gb=10, min_ram_mb=512, created_at="2024-01-01T00:00:00Z"),
    ImageSummary(id="img-centos-9",    name="CentOS Stream 9", status="active", min_disk_gb=10, min_ram_mb=512, created_at="2024-01-01T00:00:00Z"),
    ImageSummary(id="img-debian-12",   name="Debian 12", status="active", min_disk_gb=10, min_ram_mb=512, created_at="2024-01-01T00:00:00Z"),
]

def _to_detail(r: VMRecord) -> VMDetail:
    meta = {}
    try:
        meta = json.loads(r.metadata_ or "{}")
    except Exception:
        pass
    addresses = []
    if r.ip_address:
        addresses = [NetworkAddress(network="private", ip_address=r.ip_address, ip_version=4)]
    return VMDetail(
        id=r.id, name=r.name, status=r.status,
        flavor_id=r.flavor_id, image_id=r.image_id,
        created_at=r.created_at or "", addresses=addresses,
        metadata=meta, key_name=r.key_name,
        availability_zone=r.az, security_groups=["default"],
        task_state=r.task_state,
    )

def _to_summary(r: VMRecord) -> VMSummary:
    d = _to_detail(r)
    return VMSummary(**d.model_dump(include={
        "id","name","status","flavor_id","image_id",
        "created_at","updated_at","addresses","metadata"
    }))

async def _simulate_provisioning(vm_id: str):
    await asyncio.sleep(5)
    db = SessionLocal()
    try:
        vm = db.query(VMRecord).filter(VMRecord.id == vm_id).first()
        if vm and vm.status == "BUILDING":
            vm.status = "ACTIVE"
            vm.task_state = None
            vm.ip_address = f"10.0.0.{hash(vm_id) % 250 + 2}"
            db.commit()
            logger.info("mock_vm_active", vm_id=vm_id)
    finally:
        db.close()

async def _simulate_stop(vm_id: str):
    await asyncio.sleep(2)
    db = SessionLocal()
    try:
        vm = db.query(VMRecord).filter(VMRecord.id == vm_id).first()
        if vm:
            vm.status = "SHUTOFF"
            vm.task_state = None
            db.commit()
    finally:
        db.close()

async def _simulate_start(vm_id: str):
    await asyncio.sleep(2)
    db = SessionLocal()
    try:
        vm = db.query(VMRecord).filter(VMRecord.id == vm_id).first()
        if vm:
            vm.status = "ACTIVE"
            vm.task_state = None
            db.commit()
    finally:
        db.close()

async def _simulate_reboot(vm_id: str):
    await asyncio.sleep(3)
    db = SessionLocal()
    try:
        vm = db.query(VMRecord).filter(VMRecord.id == vm_id).first()
        if vm:
            vm.status = "ACTIVE"
            vm.task_state = None
            db.commit()
    finally:
        db.close()

class MockVMService:
    def __init__(self, db: Session):
        self.db = db

    def list_vms(self, status=None, name=None, limit=50, offset=0):
        q = self.db.query(VMRecord).filter(VMRecord.status != "DELETED")
        if status:
            q = q.filter(VMRecord.status == status.upper())
        if name:
            q = q.filter(VMRecord.name.contains(name))
        total = q.count()
        records = q.offset(offset).limit(limit).all()
        return [_to_summary(r) for r in records], total

    def get_vm(self, vm_id: str) -> VMDetail:
        r = self._get_or_404(vm_id)
        return _to_detail(r)

    def create_vm(self, name, flavor_id, image_id, network_id,
                  key_name=None, security_groups=None,
                  user_data=None, metadata=None, availability_zone=None):
        record = VMRecord(
            id=str(uuid.uuid4()), name=name,
            flavor_id=flavor_id, image_id=image_id,
            network_id=network_id, status="BUILDING",
            task_state="scheduling", key_name=key_name,
            az=availability_zone or "nova",
            metadata_=json.dumps(metadata or {}),
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        asyncio.create_task(_simulate_provisioning(record.id))
        logger.info("mock_vm_created", vm_id=record.id, name=name)
        return _to_detail(record)

    def delete_vm(self, vm_id: str):
        r = self._get_or_404(vm_id)
        r.status = "DELETED"
        self.db.commit()
        return ActionResponse(vm_id=vm_id, action="delete", message="VM deletion initiated")

    def start_vm(self, vm_id: str):
        r = self._get_or_404(vm_id)
        if r.status not in {"SHUTOFF", "STOPPED", "SUSPENDED"}:
            raise InvalidStateTransition(f"Cannot start VM in status '{r.status}'")
        r.status = "BUILDING"
        r.task_state = "powering-on"
        self.db.commit()
        asyncio.create_task(_simulate_start(vm_id))
        return ActionResponse(vm_id=vm_id, action="start", message="VM start initiated")

    def stop_vm(self, vm_id: str):
        r = self._get_or_404(vm_id)
        if r.status not in {"ACTIVE"}:
            raise InvalidStateTransition(f"Cannot stop VM in status '{r.status}'")
        r.task_state = "powering-off"
        self.db.commit()
        asyncio.create_task(_simulate_stop(vm_id))
        return ActionResponse(vm_id=vm_id, action="stop", message="VM stop initiated")

    def reboot_vm(self, vm_id: str, reboot_type: str = "SOFT"):
        r = self._get_or_404(vm_id)
        if r.status != "ACTIVE":
            raise InvalidStateTransition(f"Cannot reboot VM in status '{r.status}'")
        r.task_state = "rebooting"
        self.db.commit()
        asyncio.create_task(_simulate_reboot(vm_id))
        return ActionResponse(vm_id=vm_id, action="reboot", message=f"{reboot_type} reboot initiated")

    def resize_vm(self, vm_id: str, flavor_id: str):
        r = self._get_or_404(vm_id)
        r.flavor_id = flavor_id
        r.status = "VERIFY_RESIZE"
        self.db.commit()
        return ActionResponse(vm_id=vm_id, action="resize", message="Resize done — confirm with POST /vms/{id}/resize/confirm")

    def confirm_resize(self, vm_id: str):
        r = self._get_or_404(vm_id)
        r.status = "ACTIVE"
        self.db.commit()
        return ActionResponse(vm_id=vm_id, action="resize_confirm", message="Resize confirmed")

    def revert_resize(self, vm_id: str):
        r = self._get_or_404(vm_id)
        r.status = "ACTIVE"
        self.db.commit()
        return ActionResponse(vm_id=vm_id, action="resize_revert", message="Resize reverted")

    def create_snapshot(self, vm_id: str, snapshot_name: str, metadata=None):
        self._get_or_404(vm_id)
        return SnapshotResponse(image_id=f"snap-{str(uuid.uuid4())[:8]}", name=snapshot_name, status="queued")

    def get_console(self, vm_id: str, console_type: str = "novnc"):
        self._get_or_404(vm_id)
        return ConsoleResponse(url=f"https://mock-console.example.com/vnc?token={vm_id[:8]}", console_type=console_type)

    def update_metadata(self, vm_id: str, metadata: dict):
        r = self._get_or_404(vm_id)
        existing = json.loads(r.metadata_ or "{}")
        existing.update(metadata)
        r.metadata_ = json.dumps(existing)
        self.db.commit()
        return _to_detail(r)

    def list_flavors(self):
        return MOCK_FLAVORS

    def list_images(self, name=None):
        if name:
            return [i for i in MOCK_IMAGES if name.lower() in i.name.lower()]
        return MOCK_IMAGES

    def check_connectivity(self) -> bool:
        return True

    def _get_or_404(self, vm_id: str) -> VMRecord:
        r = self.db.query(VMRecord).filter(VMRecord.id == vm_id).first()
        if not r:
            raise VMNotFoundError(vm_id)
        return r
