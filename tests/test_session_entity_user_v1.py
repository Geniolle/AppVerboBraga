"""entity_user_id da sessao e validado a cada pedido (fatia A, docs/specs/passo4-refactor-handlers-multitenant.md)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User
from appgenesis.services.session import get_current_user


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Um", is_active=True), Entity(id=2, name="Dois", is_active=True)])
    session.add(Member(id=1, full_name="Pessoa", primary_phone="+351900000000", email="pessoa@x.pt"))
    session.flush()
    session.add_all([MemberEntity(member_id=1, entity_id=1, status="active"), MemberEntity(member_id=1, entity_id=2, status="active")])
    session.add(User(id=1, member_id=1, login_email="pessoa@x.pt", password_hash="x", account_status="active"))
    session.flush()
    session.add_all([EntityMember(entity_id=1, id=1, legacy_member_id=1, full_name="Pessoa"), EntityMember(entity_id=2, id=1, legacy_member_id=1, full_name="Pessoa")])
    session.flush()
    session.add_all([
        EntityUser(entity_id=1, id=1, member_id=1, login_email="pessoa@x.pt", account_status="active"),
        EntityUser(entity_id=2, id=1, member_id=1, login_email="pessoa@x.pt", account_status="active"),
    ])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _request(data):
    return SimpleNamespace(session=dict(data))


def test_valid_entity_user_is_kept(db):
    request = _request({"user_id": 1, "entity_id": 2, "entity_user_id": 1})
    assert get_current_user(request, db) is not None
    assert request.session["entity_user_id"] == 1
    assert request.session["entity_id"] == 2


def test_entity_user_of_other_entity_is_dropped(db):
    # entity_user_id 9 nao existe na entidade 2
    request = _request({"user_id": 1, "entity_id": 2, "entity_user_id": 9})
    assert get_current_user(request, db) is not None
    assert "entity_user_id" not in request.session


def test_inactive_entity_user_is_dropped(db):
    db.get(EntityUser, (2, 1)).is_active = False
    db.commit()
    request = _request({"user_id": 1, "entity_id": 2, "entity_user_id": 1})
    assert get_current_user(request, db) is not None
    assert "entity_user_id" not in request.session
