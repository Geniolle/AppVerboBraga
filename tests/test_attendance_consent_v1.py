"""Presencas: consentimento biometrico e embeddings de membros."""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, time, timezone

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity
from appgenesis.models.attendance import (
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
    FaceConsent,
    FaceEmbedding,
    OpenFace,
)
from appgenesis.models.member import Member, MemberEntity
from appgenesis.services import attendance_consent as svc
from appgenesis.services import attendance_crypto
from appgenesis.services.attendance_face_engine import MultipleFacesError, NoFaceError


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(
        attendance_crypto,
        "settings",
        dataclasses.replace(attendance_crypto.settings, ATTENDANCE_DATA_KEY=Fernet.generate_key().decode()),
    )


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    s = Session(engine, autoflush=False)
    s.add_all([Entity(id=1, name="A", is_active=True), Entity(id=2, name="B", is_active=True)])
    for mid in (1, 2, 3):
        s.add(Member(id=mid, full_name=f"M{mid}", primary_phone="1", email=f"m{mid}@x.pt"))
    s.flush()
    s.add_all(
        [
            MemberEntity(member_id=1, entity_id=1, status="active"),
            MemberEntity(member_id=2, entity_id=1, status="active"),
            MemberEntity(member_id=3, entity_id=2, status="active"),
        ]
    )
    s.add(AttendanceSettings(entity_id=1, consent_term_text="Termo", consent_term_version=3))
    s.commit()
    yield s
    s.close()
    engine.dispose()


def _embed(_b):
    return [0.1] * 128


def _count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_grant_requires_term(db):
    db.get(AttendanceSettings, 1).consent_term_version = 0
    with pytest.raises(svc.ConsentTermMissingError):
        svc.grant_consent(db, entity_id=1, member_id=1, source="admin", granted_by_user_id=9)


def test_grant_records_version_and_actor(db):
    c = svc.grant_consent(db, entity_id=1, member_id=1, source="admin", granted_by_user_id=9)
    assert (c.term_version, c.source, c.granted_by_user_id) == (3, "admin", 9)
    assert svc.get_active_consent(db, entity_id=1, member_id=1).id == c.id
    again = svc.grant_consent(db, entity_id=1, member_id=1, source="admin", granted_by_user_id=9)
    assert again.id == c.id


def test_revoke_deletes_embeddings(db):
    c = svc.grant_consent(db, entity_id=1, member_id=1, source="admin", granted_by_user_id=9)
    for _ in range(2):
        svc.add_member_embedding(db, entity_id=1, member_id=1, image_bytes=b"x", source="cadastro", embed=_embed)
    svc.revoke_consent(db, entity_id=1, member_id=1)
    assert _count(db, FaceEmbedding) == 0
    assert c.revoked_at is not None
    assert svc.get_active_consent(db, entity_id=1, member_id=1) is None


def test_add_embedding_requires_consent(db):
    with pytest.raises(svc.ConsentRequiredError):
        svc.add_member_embedding(db, entity_id=1, member_id=1, image_bytes=b"x", source="cadastro", embed=_embed)


@pytest.mark.parametrize("exc", [NoFaceError, MultipleFacesError])
def test_add_embedding_rejects_no_face_and_many_faces(db, exc):
    svc.grant_consent(db, entity_id=1, member_id=1, source="admin", granted_by_user_id=9)

    def bad(_b):
        raise exc()

    with pytest.raises(exc):
        svc.add_member_embedding(db, entity_id=1, member_id=1, image_bytes=b"x", source="cadastro", embed=bad)
    assert _count(db, FaceEmbedding) == 0


def test_add_embedding_scoped_to_entity(db):
    with pytest.raises(svc.MemberNotInEntityError):
        svc.grant_consent(db, entity_id=1, member_id=3, source="admin", granted_by_user_id=9)
    with pytest.raises(svc.MemberNotInEntityError):
        svc.add_member_embedding(db, entity_id=1, member_id=3, image_bytes=b"x", source="cadastro", embed=_embed)


def test_embedding_is_encrypted_and_roundtrips(db):
    svc.grant_consent(db, entity_id=1, member_id=1, source="admin", granted_by_user_id=9)
    e = svc.add_member_embedding(db, entity_id=1, member_id=1, image_bytes=b"x", source="cadastro", embed=_embed)
    assert e.model_version
    assert attendance_crypto.decode_vector(e.vector_encrypted) == pytest.approx([0.1] * 128, abs=1e-6)


def test_update_consent_term_increments_version(db):
    assert svc.update_consent_term(db, entity_id=1, text="Novo") == 4
    assert svc.update_consent_term(db, entity_id=2, text="Primeiro") == 1
    assert db.get(AttendanceSettings, 2).consent_term_text == "Primeiro"


def test_erase_member_attendance_data(db):
    now = datetime.now(timezone.utc)
    db.add(
        AttendanceService(
            id=1, entity_id=1, name="C", weekday=0, start_time=time(10), end_time=time(12),
            capture_start=time(9), capture_end=time(11),
        )
    )
    db.flush()
    db.add(
        AttendanceOccurrence(
            id=1, entity_id=1, service_id=1, occurrence_date=date(2026, 1, 4),
            capture_start_at=now, capture_end_at=now, ends_at=now,
        )
    )
    db.commit()
    for mid in (1, 2):
        svc.grant_consent(db, entity_id=1, member_id=mid, source="admin", granted_by_user_id=9)
        svc.add_member_embedding(db, entity_id=1, member_id=mid, image_bytes=b"x", source="cadastro", embed=_embed)
        db.add(AttendanceRecord(entity_id=1, occurrence_id=1, member_id=mid, source="facial"))
        db.add(OpenFace(entity_id=1, occurrence_id=1, expires_at=now, status="associado", resolved_member_id=mid))
    db.commit()
    svc.erase_member_attendance_data(db, entity_id=1, member_id=1)
    db.commit()
    for model in (FaceConsent, FaceEmbedding, AttendanceRecord):
        assert [r.member_id for r in db.scalars(select(model)).all()] == [2], model
    assert [r.resolved_member_id for r in db.scalars(select(OpenFace)).all()] == [2]
