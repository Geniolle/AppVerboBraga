"""Presencas: rostos em aberto e associacao."""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, time, timedelta, timezone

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
    FaceEmbedding,
    OpenFace,
)
from appgenesis.models.member import Member, MemberEntity
from appgenesis.services import attendance_consent as consent
from appgenesis.services import attendance_crypto
from appgenesis.services import attendance_open_faces as svc

TODAY = datetime.now(timezone.utc).date()
NOW = datetime.now(timezone.utc)
VEC = [0.25] * 128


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
    def _fk(conn, _r):
        conn.execute("PRAGMA foreign_keys=ON")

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
    s.add(AttendanceSettings(entity_id=1, consent_term_text="Termo", consent_term_version=1))
    s.add(
        AttendanceService(
            id=1, entity_id=1, name="C", weekday=0, start_time=time(10), end_time=time(12),
            capture_start=time(9), capture_end=time(11),
        )
    )
    s.flush()
    for oid, day in ((1, TODAY), (2, date(2020, 1, 6))):
        s.add(
            AttendanceOccurrence(
                id=oid, entity_id=1, service_id=1, occurrence_date=day,
                capture_start_at=NOW, capture_end_at=NOW, ends_at=NOW,
            )
        )
    s.commit()
    yield s
    s.close()
    engine.dispose()


VEC_OTHER = [-0.25] * 64 + [0.25] * 64  # cosseno 0 com VEC: outra pessoa


def _store(db, entity_id=1, occurrence_id=1, crop=b"jpeg", vector=VEC):
    return svc.store_open_face(
        db, entity_id=entity_id, occurrence_id=occurrence_id, crop=crop, vector=vector,
        capture_count=3, first_seen_at=NOW, last_seen_at=NOW,
    )


def _consent(db, member_id=1):
    consent.grant_consent(db, entity_id=1, member_id=member_id, source="admin", granted_by_user_id=9)


def _count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_same_person_again_adds_to_existing_open_face(db):
    first = _store(db)
    again = _store(db, crop=b"outro")
    assert again.id == first.id and _count(db, OpenFace) == 1
    assert again.capture_count == 6  # 3 + 3


@pytest.mark.parametrize(
    ("ones", "rows"),
    [
        (12, 1),  # cosseno ~0.306 com VEC: mesma pessoa, junta (acima de 0.25, abaixo de 0.363)
        (5, 2),  # cosseno ~0.198: outra pessoa, não junta
    ],
)
def test_open_face_merge_threshold(db, ones, rows):
    _store(db)
    _store(db, crop=b"outro", vector=[1.0] * ones + [0.0] * (128 - ones))
    assert _count(db, OpenFace) == rows


def test_store_sets_expiry_and_encrypts(db):
    face = _store(db)
    assert face.crop_encrypted != b"jpeg" and face.status == "aberto"
    exp = face.expires_at if face.expires_at.tzinfo else face.expires_at.replace(tzinfo=timezone.utc)
    lisbon = exp.astimezone(svc.LISBON)
    assert lisbon.date() == TODAY + timedelta(days=7) and lisbon.time() == time.max


def test_list_returns_decrypted_crop_without_vector(db):
    _store(db)
    _store(db, crop=b"outro", vector=VEC_OTHER)
    db.get(OpenFace, 2).status = "ignorado"
    db.commit()
    items = svc.list_open_faces(db, entity_id=1, occurrence_id=1)
    assert len(items) == 1 and items[0]["crop_b64"] == "anBlZw==" and "vector" not in items[0]
    assert svc.list_open_faces(db, entity_id=2, occurrence_id=1) == []


def test_list_skips_undecryptable_crop(db):
    _store(db)
    db.get(OpenFace, 1).crop_encrypted = b"lixo"
    db.commit()
    assert svc.list_open_faces(db, entity_id=1, occurrence_id=1) == []


def test_associate_requires_consent(db):
    face = _store(db)
    with pytest.raises(consent.ConsentRequiredError):
        svc.associate_open_face(db, entity_id=1, open_face_id=face.id, member_id=1, actor_user_id=9)
    db.refresh(face)
    assert face.status == "aberto" and face.crop_encrypted is not None
    assert _count(db, FaceEmbedding) == 0 and _count(db, AttendanceRecord) == 0


def test_associate_member_outside_entity(db):
    face = _store(db)
    with pytest.raises(consent.MemberNotInEntityError):
        svc.associate_open_face(db, entity_id=1, open_face_id=face.id, member_id=3, actor_user_id=9)


def test_associate_creates_record_and_embedding_and_drops_crop(db):
    face = _store(db)
    _consent(db)
    rec = svc.associate_open_face(db, entity_id=1, open_face_id=face.id, member_id=1, actor_user_id=9)
    assert (rec.source, rec.member_id, rec.occurrence_id) == ("associacao", 1, 1)
    emb = db.scalars(select(FaceEmbedding)).one()
    assert emb.source == "associacao" and emb.model_version
    assert attendance_crypto.decode_vector(emb.vector_encrypted) == pytest.approx(VEC, abs=1e-6)
    db.refresh(face)
    assert (face.status, face.resolved_member_id, face.resolved_by_user_id) == ("associado", 1, 9)
    assert face.crop_encrypted is None and face.vector_encrypted is None


def test_associate_when_record_exists_is_idempotent(db):
    face = _store(db)
    _consent(db)
    db.add(AttendanceRecord(entity_id=1, occurrence_id=1, member_id=1, source="facial"))
    db.commit()
    rec = svc.associate_open_face(db, entity_id=1, open_face_id=face.id, member_id=1, actor_user_id=9)
    assert rec.source == "facial" and _count(db, AttendanceRecord) == 1
    db.refresh(face)
    assert face.status == "associado"


def test_associate_twice_fails(db):
    face = _store(db)
    _consent(db)
    svc.associate_open_face(db, entity_id=1, open_face_id=face.id, member_id=1, actor_user_id=9)
    with pytest.raises(LookupError):
        svc.associate_open_face(db, entity_id=1, open_face_id=face.id, member_id=1, actor_user_id=9)


def test_other_entity_cannot_associate_or_ignore(db):
    face = _store(db)
    with pytest.raises(LookupError):
        svc.associate_open_face(db, entity_id=2, open_face_id=face.id, member_id=3, actor_user_id=9)
    with pytest.raises(LookupError):
        svc.ignore_open_face(db, entity_id=2, open_face_id=face.id, actor_user_id=9)


def test_ignore_drops_crop_and_vector(db):
    face = _store(db)
    svc.ignore_open_face(db, entity_id=1, open_face_id=face.id, actor_user_id=9)
    db.refresh(face)
    assert face.status == "ignorado" and face.crop_encrypted is None and face.vector_encrypted is None


def test_purge_expired(db):
    face = _store(db)
    exp = face.expires_at if face.expires_at.tzinfo else face.expires_at.replace(tzinfo=timezone.utc)
    assert svc.purge_expired_open_faces(db, now=exp - timedelta(seconds=1)) == 0
    assert svc.purge_expired_open_faces(db, now=exp) == 1
    assert _count(db, OpenFace) == 0


def test_purge_expired_also_resolved_faces(db):
    _consent(db)
    associated = _store(db)
    ignored = _store(db, vector=VEC_OTHER)
    svc.associate_open_face(db, entity_id=1, open_face_id=associated.id, member_id=1, actor_user_id=9)
    svc.ignore_open_face(db, entity_id=1, open_face_id=ignored.id, actor_user_id=9)
    exp = associated.expires_at if associated.expires_at.tzinfo else associated.expires_at.replace(tzinfo=timezone.utc)
    assert svc.purge_expired_open_faces(db, now=exp - timedelta(seconds=1)) == 0
    assert svc.purge_expired_open_faces(db, now=exp) == 2
    assert _count(db, OpenFace) == 0
    assert _count(db, AttendanceRecord) == 1  # a presenca fica


def test_store_open_face_rejects_expired_occurrence(db):
    with pytest.raises(svc.OpenFaceExpiredError):
        _store(db, occurrence_id=2)


def test_store_other_entity_occurrence_lookup_error(db):
    with pytest.raises(LookupError):
        _store(db, entity_id=2)
