from sqlalchemy import create_engine, Column, String, Text
from sqlalchemy.orm import sessionmaker, declarative_base
import uuid

DATABASE_URL = "sqlite:///./vms_mock.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

class VMRecord(Base):
    __tablename__ = "vms"
    id         = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name       = Column(String, nullable=False)
    flavor_id  = Column(String, nullable=False)
    image_id   = Column(String, nullable=False)
    network_id = Column(String, nullable=False)
    status     = Column(String, default="BUILDING")
    task_state = Column(String, nullable=True)
    key_name   = Column(String, nullable=True)
    az         = Column(String, default="nova")
    metadata_  = Column(Text, default="{}")
    created_at = Column(String)
    ip_address = Column(String, nullable=True)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    Base.metadata.create_all(bind=engine)
