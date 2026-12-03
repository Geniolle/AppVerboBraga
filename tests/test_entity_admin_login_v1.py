"""Login admin por entidade (fatia E): senha da entidade escolhida e permissao de administrador nessa entidade."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.domains.auth import use_cases
from appgenesis.domains.auth.entity_login import set_entity_user_password
from appgenesis.domains.auth.schemas import LoginFormInput
from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User

EMAIL = "admin@x.pt"
PASSWORD = "senha-admin-1"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Um", is_active=True), Entity(id=2, name="Dois", is_active=True)])
    session.add(Member(id=1, full_name="Admin", primary_phone="+351900000000", email=EMAIL))
    session.flush()
    session.add_all([MemberEntity(member_id=1, entity_id=1, status="active"), MemberEntity(member_id=1, entity_id=2, status="active")])
    session.add(User(id=1, member_id=1, login_email=EMAIL, password_hash="legado", account_status="active"))
    session.flush()
    session.add_all([EntityMember(entity_id=1, id=1, legacy_member_id=1, full_name="Admin"), EntityMember(entity_id=2, id=1, legacy_member_id=1, full_name="Admin")])
    session.flush()
    session.add_all([
        EntityUser(entity_id=1, id=1, member_id=1, login_email=EMAIL, account_status="active"),
        EntityUser(entity_id=2, id=1, member_id=1, login_email=EMAIL, account_status="active"),
    ])
    session.flush()
    set_entity_user_password(session, 1, 1, PASSWORD)
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _login(db, entity_id, password=PASSWORD):
    request = SimpleNamespace(session={})
    form = LoginFormInput(email=EMAIL, password=password, entity_id=str(entity_id), login_mode="admin")
    return use_cases.execute_login(db, request, form)


def test_admin_login_with_entity_password_succeeds(db, monkeypatch):
    monkeypatch.setattr(use_cases, "is_admin_user", lambda *_: True)
    result = _login(db, 1)
    assert isinstance(result, use_cases.LoginSuccess)
    assert result.selected_entity_context["id"] == 1
    assert result.entity_user_id == 1


def test_admin_login_refused_for_non_admin(db, monkeypatch):
    monkeypatch.setattr(use_cases, "is_admin_user", lambda *_: False)
    result = _login(db, 1)
    assert isinstance(result, use_cases.LoginFailure)
    assert result.status_code == 403


def test_admin_login_refused_for_entity_without_password(db, monkeypatch):
    monkeypatch.setattr(use_cases, "is_admin_user", lambda *_: True)
    # entidade 2 nao tem senha definida: nao pode entrar como admin nela
    result = _login(db, 2)
    assert isinstance(result, use_cases.LoginFailure)
    assert result.status_code == 401


def test_admin_login_wrong_password_is_refused(db, monkeypatch):
    monkeypatch.setattr(use_cases, "is_admin_user", lambda *_: True)
    result = _login(db, 1, password="errada-123")
    assert isinstance(result, use_cases.LoginFailure)
    assert result.status_code == 401
