"""Presencas: API autenticada do agente."""

from __future__ import annotations

import dataclasses
import importlib
from datetime import date, datetime, time, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, Entity
from appgenesis.models.attendance import (
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
    FaceConsent,
    FaceEmbedding,
)
from appgenesis.models.member import Member, MemberEntity
from appgenesis.services import attendance_crypto
from appgenesis.services.attendance_devices import create_device, revoke_device

api_module = importlib.import_module("appgenesis.routes.attendance.api")
open_faces_module = importlib.import_module("appgenesis.services.attendance_open_faces")

DAY = date(2026, 12, 6)
AT = datetime(2026, 12, 6, 10, 30, tzinfo=timezone.utc)  # dentro da janela
OUT = datetime(2026, 12, 6, 20, 0, tzinfo=timezone.utc)  # fora da janela


class _FixedNow(datetime):
    @classmethod
    def now(cls, tz=None):
        return AT.astimezone(tz)


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(
        attendance_crypto,
        "settings",
        dataclasses.replace(attendance_crypto.settings, ATTENDANCE_DATA_KEY=Fernet.generate_key().decode()),
    )


@pytest.fixture()
def env(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    with factory() as s:
        s.add_all([Entity(id=1, name="A", is_active=True), Entity(id=2, name="B", is_active=True)])
        for mid in (1, 2, 3, 4):
            s.add(Member(id=mid, full_name=f"M{mid}", primary_phone="1", email=f"m{mid}@x.pt"))
        s.flush()
        s.add_all(
            [MemberEntity(member_id=m, entity_id=e, status="active") for m, e in ((1, 1), (2, 1), (3, 2), (4, 1))]
        )
        # 1, 2 (entidade 1) e 3 (entidade 2) com consentimento; 4 sem.
        s.add_all(
            [FaceConsent(entity_id=e, member_id=m, term_version=1, source="admin") for m, e in ((1, 1), (2, 1), (3, 2))]
        )
        s.add_all([AttendanceSettings(entity_id=1, enabled=True), AttendanceSettings(entity_id=2, enabled=True)])
        s.add(
            AttendanceService(
                id=1, entity_id=1, name="Culto", weekday=DAY.weekday(), start_time=time(10), end_time=time(12),
                capture_start=time(10), capture_end=time(12),
            )
        )
        s.flush()
        s.add(
            AttendanceOccurrence(
                entity_id=1, service_id=1, occurrence_date=DAY,
                capture_start_at=datetime(2026, 12, 6, 10, tzinfo=timezone.utc),
                capture_end_at=datetime(2026, 12, 6, 12, tzinfo=timezone.utc),
                ends_at=datetime(2026, 12, 6, 12, tzinfo=timezone.utc),
            )
        )
        s.commit()
        _, token1 = create_device(s, entity_id=1, name="Sala")
        _, token2 = create_device(s, entity_id=2, name="Outra")
    monkeypatch.setattr(api_module, "SessionLocal", factory)
    monkeypatch.setattr(api_module, "_lisbon_today", lambda: DAY)
    monkeypatch.setattr(open_faces_module, "datetime", _FixedNow)  # relogio fixo: sem ele a ocorrencia expira
    app = FastAPI()
    app.include_router(api_module.router)
    yield type("E", (), {"client": TestClient(app), "factory": factory, "t1": token1, "t2": token2})
    engine.dispose()


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _post(env, items, token=None):
    return env.client.post("/api/attendance/v1/records", json={"items": items}, headers=_h(token or env.t1))


def _item(member_id=1, at=AT, score=0.8):
    return {"member_id": member_id, "detected_at": at.isoformat(), "score": score}


def _count(env):
    with env.factory() as s:
        return s.scalar(select(func.count()).select_from(AttendanceRecord))


def test_requires_valid_token(env):
    url = "/api/attendance/v1/embeddings"
    r = env.client.get(url)
    assert r.status_code == 401 and "detail" in r.json()
    assert env.client.get(url, headers=_h("errado")).status_code == 401
    assert env.client.get(url, headers={"Authorization": "Basic xx"}).status_code == 401
    assert env.client.get(url, headers=_h(env.t1)).status_code == 200


def test_revoked_device_rejected(env):
    with env.factory() as s:
        revoke_device(s, entity_id=1, device_id=1)
    assert env.client.get("/api/attendance/v1/embeddings", headers=_h(env.t1)).status_code == 401


def test_embeddings_only_from_device_entity(env):
    from appgenesis.services.attendance_crypto import encode_vector

    with env.factory() as s:
        s.add_all(
            [
                FaceEmbedding(entity_id=1, member_id=1, vector_encrypted=encode_vector([0.5] * 4),
                              model_version="v", source="cadastro"),
                FaceEmbedding(entity_id=2, member_id=3, vector_encrypted=encode_vector([0.25] * 4),
                              model_version="v", source="cadastro"),
            ]
        )
        s.commit()
    one = env.client.get("/api/attendance/v1/embeddings", headers=_h(env.t1)).json()
    two = env.client.get("/api/attendance/v1/embeddings", headers=_h(env.t2)).json()
    assert [i["member_id"] for i in one["items"]] == [1] and one["items"][0]["vector"] == [0.5] * 4
    assert [i["member_id"] for i in two["items"]] == [3]
    assert one["model_version"]


def test_occurrences_creates_for_day_and_validates_date(env, monkeypatch):
    monkeypatch.setattr(api_module, "_lisbon_today", lambda: date(2026, 12, 13))
    r = env.client.get("/api/attendance/v1/occurrences", params={"date": "2026-12-13"}, headers=_h(env.t1))
    assert r.status_code == 200 and len(r.json()["items"]) == 1  # nova ocorrencia criada
    assert env.client.get("/api/attendance/v1/occurrences", params={"date": "x"}, headers=_h(env.t1)).status_code == 422
    r2 = env.client.get("/api/attendance/v1/occurrences", params={"date": "2026-12-13"}, headers=_h(env.t2))
    assert r2.json()["items"] == []


def test_records_idempotent_and_scoped(env):
    assert _post(env, [_item(1)]).json() == {"accepted": 1, "ignored": 0}
    assert _post(env, [_item(1)]).json() == {"accepted": 0, "ignored": 1}
    assert _count(env) == 1
    assert _post(env, [_item(3)]).json() == {"accepted": 0, "ignored": 1}  # membro da entidade 2
    assert _post(env, [_item(2, at=AT.replace(tzinfo=None))]).json()["accepted"] == 1  # naive = UTC


def test_records_ignore_member_without_active_consent(env):
    assert _post(env, [_item(4)]).json() == {"accepted": 0, "ignored": 1}
    with env.factory() as s:
        c = s.scalars(select(FaceConsent).where(FaceConsent.member_id == 2)).one()
        c.revoked_at = AT
        s.commit()
    assert _post(env, [_item(2)]).json() == {"accepted": 0, "ignored": 1}
    assert _count(env) == 0


def test_records_outside_window_ignored(env):
    assert _post(env, [_item(1, at=OUT)]).json() == {"accepted": 0, "ignored": 1}


def test_records_malformed_ignored_and_limits(env):
    bad = [{"member_id": "x"}, {"member_id": 1, "detected_at": "nao-data"}, "lixo", _item(1, score="a")]
    assert _post(env, bad + [_item(1)]).json() == {"accepted": 1, "ignored": 4}
    assert _post(env, [_item(1)] * 501).status_code == 413
    assert env.client.post("/api/attendance/v1/records", json={"x": 1}, headers=_h(env.t1)).status_code == 422
    assert env.client.post("/api/attendance/v1/records", json={"items": []}).status_code == 401


def test_unauthenticated_checked_before_body_and_date(env):
    assert env.client.post("/api/attendance/v1/records", content=b"{nao json").status_code == 401
    assert env.client.get("/api/attendance/v1/occurrences", params={"date": "x"}).status_code == 401


def test_records_body_too_large_413(env):
    big = b'{"items": [], "pad": "' + b"a" * (1024 * 1024) + b'"}'
    assert env.client.post("/api/attendance/v1/records", content=big, headers=_h(env.t1)).status_code == 413


def test_records_race_integrity_error_ignored(env, monkeypatch):
    from sqlalchemy.orm import Session

    assert _post(env, [_item(1)]).json()["accepted"] == 1
    original = Session.scalar

    def scalar(self, stmt, *a, **k):
        # pre-check de existencia "perde" a corrida: o insert bate no unique
        if "FROM attendance_records" in str(stmt):
            return None
        return original(self, stmt, *a, **k)

    monkeypatch.setattr(Session, "scalar", scalar)
    r = _post(env, [_item(1), _item(2)])
    assert r.status_code == 200 and r.json() == {"accepted": 1, "ignored": 1}
    monkeypatch.setattr(Session, "scalar", original)
    assert _count(env) == 2


def test_embeddings_skip_corrupt_row(env):
    from appgenesis.services.attendance_crypto import encode_vector

    with env.factory() as s:
        s.add_all(
            [
                FaceEmbedding(entity_id=1, member_id=1, vector_encrypted=b"lixo", model_version="v", source="cadastro"),
                FaceEmbedding(entity_id=1, member_id=2, vector_encrypted=encode_vector([0.5] * 4),
                              model_version="v", source="cadastro"),
            ]
        )
        s.commit()
    r = env.client.get("/api/attendance/v1/embeddings", headers=_h(env.t1))
    assert r.status_code == 200 and [i["member_id"] for i in r.json()["items"]] == [2]


# --- rostos em aberto ---

OPEN_URL = "/api/attendance/v1/open-faces"


def _open_data(**over):
    import json as _json

    data = {
        "occurrence_id": "1", "vector": _json.dumps([0.5] * 128), "capture_count": "3",
        "first_seen_at": "2026-12-06T10:30:00", "last_seen_at": "2026-12-06T10:31:00+00:00",
    }
    data.update(over)
    return data


def _open_post(env, token=None, data=None, crop=b"\xff\xd8jpeg"):
    return env.client.post(
        OPEN_URL, data=data or _open_data(), files={"crop": ("c.jpg", crop, "image/jpeg")},
        headers=_h(token or env.t1),
    )


def test_open_face_stored_encrypted(env):
    from appgenesis.models.attendance import OpenFace

    r = _open_post(env)
    assert r.status_code == 201
    with env.factory() as s:
        face = s.get(OpenFace, r.json()["id"])
        assert face.entity_id == 1 and face.capture_count == 3 and face.crop_encrypted != b"\xff\xd8jpeg"
        assert attendance_crypto.decrypt_bytes(face.crop_encrypted) == b"\xff\xd8jpeg"


def test_open_face_requires_auth_before_body(env):
    assert env.client.post(OPEN_URL, content=b"lixo").status_code == 401
    assert _open_post(env, token="errado").status_code == 401


def test_open_face_rejects_oversized_crop(env):
    assert _open_post(env, crop=b"a" * (200 * 1024 + 1)).status_code == 413


def test_open_face_rejects_oversized_body(env):
    headers = {**_h(env.t1), "Content-Type": "multipart/form-data; boundary=x"}
    assert env.client.post(OPEN_URL, content=b"a" * (512 * 1024 + 1), headers=headers).status_code == 413


@pytest.mark.parametrize(
    "over",
    [
        {"vector": "[1, 2]"},
        {"vector": "nao-json"},
        {"vector": "[" + ",".join(["1e999"] * 128) + "]"},
        {"vector": "[" + ",".join(['"a"'] * 128) + "]"},
        {"capture_count": "0"},
        {"capture_count": "x"},
        {"first_seen_at": "ontem"},
        {"occurrence_id": "x"},
    ],
)
def test_open_face_validation_422(env, over):
    assert _open_post(env, data=_open_data(**over)).status_code == 422


def test_open_face_missing_crop_422(env):
    r = env.client.post(OPEN_URL, data=_open_data(), files={"x": ("a", b"1")}, headers=_h(env.t1))
    assert r.status_code == 422


def test_open_face_other_entity_404_and_expired_410(env):
    assert _open_post(env, token=env.t2).status_code == 404
    with env.factory() as s:
        s.add(
            AttendanceOccurrence(
                id=9, entity_id=1, service_id=1, occurrence_date=date(2020, 1, 5),
                capture_start_at=AT, capture_end_at=AT, ends_at=AT,
            )
        )
        s.commit()
    assert _open_post(env, data=_open_data(occurrence_id="9")).status_code == 410


# --- revisao final: chave em falta, modulo desligado, membros ativos, data do agente ---


def test_key_missing_returns_503_not_500(env, monkeypatch):
    from appgenesis.services.attendance_crypto import encode_vector

    with env.factory() as s:
        s.add(FaceEmbedding(entity_id=1, member_id=1, vector_encrypted=encode_vector([0.5] * 4),
                            model_version="v", source="cadastro"))
        s.commit()
    monkeypatch.setattr(
        attendance_crypto, "settings", dataclasses.replace(attendance_crypto.settings, ATTENDANCE_DATA_KEY="")
    )
    r = env.client.get("/api/attendance/v1/embeddings", headers=_h(env.t1))
    assert r.status_code == 503 and "ATTENDANCE_DATA_KEY" in r.json()["detail"]
    r = _open_post(env)
    assert r.status_code == 503 and "ATTENDANCE_DATA_KEY" in r.json()["detail"]


@pytest.mark.parametrize("state", ["disabled", "missing"])
def test_module_off_stops_device_processing(env, state):
    from appgenesis.models.attendance import OpenFace
    from appgenesis.services.attendance_crypto import encode_vector

    with env.factory() as s:
        cfg = s.get(AttendanceSettings, 1)
        if state == "disabled":
            cfg.enabled = False
        else:
            s.delete(cfg)
        s.add(FaceEmbedding(entity_id=1, member_id=1, vector_encrypted=encode_vector([0.5] * 4),
                            model_version="v", source="cadastro"))
        s.commit()
        occurrences_before = s.scalar(select(func.count()).select_from(AttendanceOccurrence))
    r = env.client.get("/api/attendance/v1/occurrences", params={"date": DAY.isoformat()}, headers=_h(env.t1))
    assert r.status_code == 200 and r.json()["items"] == []
    r = env.client.get("/api/attendance/v1/occurrences", params={"date": "2026-12-07"}, headers=_h(env.t1))
    assert r.status_code == 200 and r.json()["items"] == []
    r = env.client.get("/api/attendance/v1/embeddings", headers=_h(env.t1))
    assert r.status_code == 200 and r.json()["items"] == []
    assert _post(env, [_item(1)]).json() == {"accepted": 0, "ignored": 1}
    r = _open_post(env)
    assert 200 <= r.status_code < 300
    with env.factory() as s:
        assert s.scalar(select(func.count()).select_from(OpenFace)) == 0
        assert s.scalar(select(func.count()).select_from(AttendanceOccurrence)) == occurrences_before
    assert _count(env) == 0


def test_embeddings_only_members_with_active_link(env):
    from appgenesis.services.attendance_crypto import encode_vector

    with env.factory() as s:
        for mid in (1, 2):
            s.add(FaceEmbedding(entity_id=1, member_id=mid, vector_encrypted=encode_vector([0.5] * 4),
                                model_version="v", source="cadastro"))
        s.scalars(select(MemberEntity).where(MemberEntity.member_id == 2)).one().status = "inactive"
        s.commit()
    r = env.client.get("/api/attendance/v1/embeddings", headers=_h(env.t1))
    assert [i["member_id"] for i in r.json()["items"]] == [1]


def test_occurrences_date_must_be_lisbon_today_plus_minus_one(env):
    get = lambda d: env.client.get("/api/attendance/v1/occurrences", params={"date": d}, headers=_h(env.t1))
    for ok in ("2026-12-05", "2026-12-06", "2026-12-07"):
        assert get(ok).status_code == 200
    for bad in ("2026-12-04", "2026-12-08", "2020-01-01"):
        r = get(bad)
        assert r.status_code == 422 and "data" in r.json()["detail"].lower()
