"""Presencas: apagar membro ou entidade com dados de presenca (FKs sem cascade, como no Postgres)."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from unittest.mock import patch
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

import appgenesis.routes.entities.delete_handler as entity_delete_module
from appgenesis.models import Base, Entity
from appgenesis.models.attendance import (
    AttendanceDevice,
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
    FaceConsent,
    FaceEmbedding,
    OpenFace,
)
from appgenesis.models.member import Member, MemberEntity
from appgenesis.repositories.user_repository import delete_member_with_links

AT = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)
ATTENDANCE_MODELS = (
    AttendanceRecord, OpenFace, AttendanceOccurrence, AttendanceService, FaceEmbedding, FaceConsent,
    AttendanceDevice, AttendanceSettings,
)


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk(conn, _r):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    with factory() as s:
        s.add_all([Entity(id=1, name="A", is_active=False), Entity(id=2, name="B", is_active=True)])
        for mid in (1, 2):
            s.add(Member(id=mid, full_name=f"M{mid}", primary_phone="1", email=f"m{mid}@x.pt"))
        s.flush()
        for eid in (1, 2):
            s.add_all([MemberEntity(member_id=m, entity_id=eid, status="active") for m in (1, 2)])
            s.add(AttendanceSettings(entity_id=eid, enabled=True))
            s.add(AttendanceService(id=eid, entity_id=eid, name="Culto", weekday=6, start_time=time(10),
                                    end_time=time(12), capture_start=time(9), capture_end=time(11)))
            s.add(AttendanceDevice(entity_id=eid, name="Sala", token_hash=f"h{eid}"))
            s.flush()
            s.add(AttendanceOccurrence(id=eid, entity_id=eid, service_id=eid, occurrence_date=date(2026, 12, 6),
                                       capture_start_at=AT, capture_end_at=AT, ends_at=AT))
            s.flush()
            for mid in (1, 2):
                s.add(FaceConsent(entity_id=eid, member_id=mid, term_version=1, source="admin"))
                s.add(FaceEmbedding(entity_id=eid, member_id=mid, vector_encrypted=b"x", model_version="v",
                                    source="cadastro"))
                s.add(AttendanceRecord(entity_id=eid, occurrence_id=eid, member_id=mid, source="facial",
                                       detected_at=AT))
                s.add(OpenFace(entity_id=eid, occurrence_id=eid, status="associado", resolved_member_id=mid,
                               expires_at=AT))
            s.add(OpenFace(entity_id=eid, occurrence_id=eid, status="aberto", crop_encrypted=b"c", expires_at=AT))
        s.commit()
    yield factory
    engine.dispose()


def _count(s, model, **where) -> int:
    stmt = select(func.count()).select_from(model)
    for column, value in where.items():
        stmt = stmt.where(getattr(model, column) == value)
    return int(s.scalar(stmt))


def test_delete_member_removes_attendance_data_in_all_entities(factory):
    with factory() as s:
        delete_member_with_links(s, 1)
        s.commit()
    with factory() as s:
        assert s.get(Member, 1) is None
        for model in (FaceEmbedding, FaceConsent, AttendanceRecord):
            assert _count(s, model, member_id=1) == 0
            assert _count(s, model, member_id=2) == 2  # o outro membro fica intacto
        assert _count(s, OpenFace, resolved_member_id=1) == 0
        assert _count(s, OpenFace, resolved_member_id=2) == 2
        assert _count(s, OpenFace, status="aberto") == 2


def _request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/entities/delete", "headers": []})


OWNER_PERMS = {"can_manage_tenant_structure": True, "can_manage_all_entities": True, "allowed_entity_ids": {1, 2}}


def test_delete_entity_removes_its_attendance_data(factory):
    with patch.object(entity_delete_module, "SessionLocal", factory), patch.object(
        entity_delete_module, "get_current_user", return_value={"id": 9, "login_email": "o@x.pt"}
    ), patch.object(entity_delete_module, "get_session_entity_id", return_value=2), patch.object(
        entity_delete_module, "is_admin_user", return_value=True
    ), patch.object(entity_delete_module, "get_user_entity_permissions", return_value=OWNER_PERMS):
        response = entity_delete_module.delete_entity(
            request=_request(), entity_id="1", return_menu="", return_admin_tab="", return_target=""
        )
    assert response.status_code == 303
    location = unquote_plus(response.headers["location"])
    assert "excluida com sucesso" in location, location
    with factory() as s:
        assert s.get(Entity, 1) is None
        for model in ATTENDANCE_MODELS:
            assert _count(s, model, entity_id=1) == 0, model.__name__
            assert _count(s, model, entity_id=2) > 0, model.__name__
