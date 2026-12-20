import time
import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def new_id():
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('USER', 'ADMIN')"),
                      CheckConstraint("status IN ('ACTIVE', 'DISABLED')"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(10), default="USER")
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()))


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()))
    expires_at: Mapped[int] = mapped_column(index=True)


class SystemLog(Base):
    __tablename__ = "system_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()), index=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Person(Base):
    __tablename__ = "persons"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str] = mapped_column(String(50), unique=True)
    consent: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()))


class DeviceSession(Base):
    __tablename__ = "device_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16))
    path: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()))


class Measurement(Base):
    __tablename__ = "measurements"
    __table_args__ = (UniqueConstraint("owner_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("persons.id"), nullable=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("device_sessions.id"), nullable=True)
    trial_uuid: Mapped[str | None] = mapped_column(String(36), unique=True, nullable=True)
    station_slot: Mapped[int | None] = mapped_column(unique=True, nullable=True)
    purpose: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24), default="CREATED")
    draft_name: Mapped[str] = mapped_column(String(100), default="")
    auto_name: Mapped[str] = mapped_column(String(100), default="")
    idempotency_key: Mapped[str] = mapped_column(String(100))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()))
    ended_at: Mapped[int | None] = mapped_column(nullable=True)


class OdorSample(Base):
    __tablename__ = "odor_samples"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    measurement_id: Mapped[str] = mapped_column(ForeignKey("measurements.id"), unique=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    reference_person_id: Mapped[str | None] = mapped_column(ForeignKey("persons.id"), nullable=True)
    reference_status: Mapped[str] = mapped_column(String(20), default="QUERY")
    display_name: Mapped[str] = mapped_column(String(100))
    mode: Mapped[str] = mapped_column(String(16))
    folder: Mapped[str] = mapped_column(Text)
    raw_sha256: Mapped[str] = mapped_column(String(64))
    process_status: Mapped[str] = mapped_column(String(16))
    finalized: Mapped[bool] = mapped_column(default=False)
    qc: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()))


class InferenceResult(Base):
    __tablename__ = "inference_results"
    __table_args__ = (UniqueConstraint("requested_by", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    sample_id: Mapped[str] = mapped_column(ForeignKey("odor_samples.id"), index=True)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    task: Mapped[str] = mapped_column(String(24))
    target_person_id: Mapped[str | None] = mapped_column(ForeignKey("persons.id"), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    synthetic: Mapped[bool] = mapped_column(default=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    request_config: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    created_at: Mapped[int] = mapped_column(default=lambda: int(time.time()))
    finished_at: Mapped[int | None] = mapped_column(nullable=True)
