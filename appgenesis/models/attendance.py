"""Presencas por reconhecimento facial (multi-tenant por entity_id).

Vetores e recortes faciais ficam cifrados (Fernet, ver services/attendance_crypto.py).
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base

ATTENDANCE_STATUSES = ("aberto", "em_revisao", "concluido")
ATTENDANCE_RECORD_SOURCES = ("facial", "associacao")
FACE_CONSENT_SOURCES = ("self", "admin")
FACE_EMBEDDING_SOURCES = ("cadastro", "associacao")
OPEN_FACE_STATUSES = ("aberto", "associado", "ignorado")

_ID = BigInteger().with_variant(Integer(), "sqlite")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class AttendanceSettings(Base):
    __tablename__ = "attendance_settings"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    absence_streak_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=2, server_default=text("2"))
    alert_member_ids: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default=text("'[]'"))
    consent_term_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    consent_term_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class AttendanceService(Base):
    __tablename__ = "attendance_services"

    id: Mapped[int] = mapped_column(_ID, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    weekday: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    service_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    capture_start: Mapped[time] = mapped_column(Time, nullable=False)
    capture_end: Mapped[time] = mapped_column(Time, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        CheckConstraint(
            "(weekday IS NULL) <> (service_date IS NULL)",
            name="ck_attendance_services_weekday_xor_date",
        ),
    )


class AttendanceOccurrence(Base):
    __tablename__ = "attendance_occurrences"

    id: Mapped[int] = mapped_column(_ID, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False, index=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("attendance_services.id"), nullable=False)
    occurrence_date: Mapped[date] = mapped_column(Date, nullable=False)
    capture_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    capture_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="aberto", server_default=text("'aberto'"))
    review_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    alert_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("service_id", "occurrence_date", name="uq_attendance_occurrences_service_date"),
        CheckConstraint(_in_list("status", ATTENDANCE_STATUSES), name="ck_attendance_occurrences_status"),
    )


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"

    id: Mapped[int] = mapped_column(_ID, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False, index=True)
    occurrence_id: Mapped[int] = mapped_column(ForeignKey("attendance_occurrences.id"), nullable=False)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    __table_args__ = (
        UniqueConstraint("occurrence_id", "member_id", name="uq_attendance_records_occurrence_member"),
        CheckConstraint(_in_list("source", ATTENDANCE_RECORD_SOURCES), name="ck_attendance_records_source"),
    )


class FaceConsent(Base):
    __tablename__ = "face_consents"

    id: Mapped[int] = mapped_column(_ID, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False, index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), nullable=False)
    term_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    granted_by_user_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (CheckConstraint(_in_list("source", FACE_CONSENT_SOURCES), name="ck_face_consents_source"),)


class FaceEmbedding(Base):
    __tablename__ = "face_embeddings"

    id: Mapped[int] = mapped_column(_ID, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False, index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), nullable=False)
    vector_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    model_version: Mapped[str] = mapped_column(String(60), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (CheckConstraint(_in_list("source", FACE_EMBEDDING_SOURCES), name="ck_face_embeddings_source"),)


class OpenFace(Base):
    __tablename__ = "open_faces"

    id: Mapped[int] = mapped_column(_ID, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False, index=True)
    occurrence_id: Mapped[int] = mapped_column(ForeignKey("attendance_occurrences.id"), nullable=False)
    crop_encrypted: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    vector_encrypted: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    capture_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="aberto", server_default=text("'aberto'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_member_id: Mapped[Optional[int]] = mapped_column(ForeignKey("members.id"), nullable=True)
    resolved_by_user_id: Mapped[Optional[int]] = mapped_column(nullable=True)

    __table_args__ = (CheckConstraint(_in_list("status", OPEN_FACE_STATUSES), name="ck_open_faces_status"),)


class AttendanceDevice(Base):
    __tablename__ = "attendance_devices"

    id: Mapped[int] = mapped_column(_ID, primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
