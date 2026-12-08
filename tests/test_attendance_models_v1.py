"""Presencas: modelo de dados e cifra."""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, time, timezone

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, Member, MemberEntity
from appgenesis.models.attendance import AttendanceOccurrence, AttendanceRecord, AttendanceService
from appgenesis.services import attendance_crypto
from appgenesis.services.attendance_crypto import (
    AttendanceDataError,
    AttendanceKeyMissingError,
    decrypt_bytes,
    decode_vector,
    encode_vector,
    encrypt_bytes,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = Session(engine, autoflush=False)
    session.add_all([Entity(id=1, name="Verbo Braga", is_active=True), Entity(id=2, name="Outra", is_active=True)])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _service(**kw):
    base = dict(
        entity_id=1, name="Culto", start_time=time(19), end_time=time(21),
        capture_start=time(18, 30), capture_end=time(19, 30),
    )
    base.update(kw)
    return AttendanceService(**base)


def _set_key(monkeypatch, key):
    monkeypatch.setattr(
        attendance_crypto, "settings", dataclasses.replace(attendance_crypto.settings, ATTENDANCE_DATA_KEY=key)
    )


def test_record_unique_per_occurrence_and_member(db):
    member = Member(full_name="Ana", primary_phone="910000000", email="ana@x.pt")
    service = _service(weekday=6)
    db.add_all([member, service])
    db.commit()
    now = datetime.now(timezone.utc)
    occ = AttendanceOccurrence(
        entity_id=1, service_id=service.id, occurrence_date=date(2026, 12, 6),
        capture_start_at=now, capture_end_at=now, ends_at=now,
    )
    db.add(occ)
    db.commit()
    db.add(AttendanceRecord(entity_id=1, occurrence_id=occ.id, member_id=member.id, source="facial"))
    db.commit()
    db.add(AttendanceRecord(entity_id=1, occurrence_id=occ.id, member_id=member.id, source="facial"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_member_entity_tracks_attendance_by_default(db):
    member = Member(full_name="Ana", primary_phone="910000000", email="ana@x.pt")
    db.add(member)
    db.commit()
    link = MemberEntity(member_id=member.id, entity_id=1)
    db.add(link)
    db.commit()
    assert link.track_attendance is True


def test_vector_roundtrip_is_encrypted(monkeypatch):
    _set_key(monkeypatch, Fernet.generate_key().decode())
    blob = encode_vector([0.5] * 128)
    assert b"\x00\x00\x00?" not in blob and decode_vector(blob) == pytest.approx([0.5] * 128)


def test_missing_key_raises(monkeypatch):
    _set_key(monkeypatch, "")
    with pytest.raises(AttendanceKeyMissingError):
        encrypt_bytes(b"x")


def test_invalid_key_raises(monkeypatch):
    _set_key(monkeypatch, "nao-e-uma-chave")
    with pytest.raises(AttendanceKeyMissingError):
        encrypt_bytes(b"x")


def test_service_requires_weekday_xor_date(db):
    db.add(_service())
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(_service(weekday=1, service_date=date(2026, 12, 25)))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(_service(service_date=date(2026, 12, 25)))
    db.commit()


def test_wrong_key_raises_data_error(monkeypatch):
    _set_key(monkeypatch, Fernet.generate_key().decode())
    blob = encode_vector([0.5] * 4)
    _set_key(monkeypatch, Fernet.generate_key().decode())
    with pytest.raises(AttendanceDataError):
        decode_vector(blob)


def test_tampered_token_raises_data_error(monkeypatch):
    _set_key(monkeypatch, Fernet.generate_key().decode())
    blob = bytearray(encrypt_bytes(b"abcd"))
    blob[-5] ^= 1
    with pytest.raises(AttendanceDataError):
        decrypt_bytes(bytes(blob))


def test_vector_payload_not_multiple_of_four_raises_data_error(monkeypatch):
    _set_key(monkeypatch, Fernet.generate_key().decode())
    with pytest.raises(AttendanceDataError):
        decode_vector(encrypt_bytes(b"12345"))
