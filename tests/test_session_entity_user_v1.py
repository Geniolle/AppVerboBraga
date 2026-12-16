"""entity_user_id da sessao e validado a cada pedido (fatia A, docs/specs/passo4-refactor-handlers-multitenant.md)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.domains.auth.entity_login import set_entity_user_password
from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User
from appgenesis.services.session import credential_version, get_current_user, set_authenticated_session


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
    return SimpleNamespace(session={"credential_version": credential_version("x"), "session_version": "0", **data})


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


def test_legacy_cookie_without_version_requires_login(db):
    request = SimpleNamespace(session={"user_id": 1})
    assert get_current_user(request, db) is None
    assert request.session == {}


def test_user_password_change_revokes_session(db):
    request = SimpleNamespace(session={})
    user = db.get(User, 1)
    set_authenticated_session(request, user, "Pessoa")
    assert get_current_user(request, db) is not None
    user.password_hash = "updated"
    db.commit()
    assert get_current_user(request, db) is None
    assert request.session == {}


def test_entity_password_change_revokes_session_after_entity_switch(db):
    request = SimpleNamespace(session={"entity_id": 1})
    entity_user = db.get(EntityUser, (1, 1))
    set_authenticated_session(
        request, db.get(User, 1), "Pessoa", (1, 1, credential_version(entity_user.password_hash))
    )
    assert get_current_user(request, db) is not None
    request.session["entity_id"] = 2
    assert get_current_user(request, db) is not None
    entity_user.password_hash = "updated"
    db.commit()
    assert get_current_user(request, db) is None
    assert request.session == {}


def test_entity_password_change_revokes_sessions_for_same_account_only(db):
    db.add(Member(id=2, full_name="Outro", primary_phone="+351900000001", email="outro@x.pt"))
    db.flush()
    db.add(User(id=2, member_id=2, login_email="outro@x.pt", password_hash="y", account_status="active"))
    db.commit()
    first = SimpleNamespace(session={})
    second = SimpleNamespace(session={})
    set_authenticated_session(first, db.get(User, 1), "Pessoa")
    set_authenticated_session(second, db.get(User, 2), "Outro")
    assert get_current_user(first, db) is not None
    assert get_current_user(second, db) is not None

    set_entity_user_password(db, 2, 1, "nova-palavra-passe")
    db.commit()

    assert get_current_user(first, db) is None
    assert get_current_user(second, db) is not None
