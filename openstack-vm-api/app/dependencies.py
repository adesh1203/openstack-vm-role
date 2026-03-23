from fastapi import Depends
from app.config import get_settings


def get_db():
    from app.db import SessionLocal
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_vm_service(db=Depends(get_db)):
    settings = get_settings()
    if settings.use_mock:
        from app.services.mock_service import MockVMService
        return MockVMService(db)
    else:
        from app.services.openstack_service import vm_service
        return vm_service
