"""Aceitar o convite, registar-se ou mudar o Estado vale no login da entidade (entity_users), nao so na conta global."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from appgenesis.domains.auth import use_cases
from appgenesis.domains.auth.schemas import InviteAcceptSubmitFormInput, SignupFormInput
from appgenesis.domains.auth.use_cases import (
    InviteAcceptInvalid, InviteAcceptSuccess, LoginFailure, LoginSuccess, SignupSuccess, _execute_entity_login,
    execute_invite_accept, execute_signup,
)
from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity
from appgenesis.routes.users import update_handler
from appgenesis.services.entity_scoped_sync import mirror_account_status
from appgenesis.services.user_member import ensure_user_for_member

EMAIL, PASSWORD = "pessoa@x.pt", "senha-forte-1"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([Entity(id=1, name="Um", is_active=True), Entity(id=2, name="Dois", is_active=True)])
        session.commit()
        yield session
    engine.dispose()


def _invited(db, *entities):
    """Uma conta pendente, criada como no ecra de utilizadores."""
    member = Member(full_name="Convidada", primary_phone="+351910000000", email=EMAIL)
    db.add(member)
    db.flush()
    db.add_all([MemberEntity(member_id=member.id, entity_id=entity_id, status="active") for entity_id in entities])
    db.flush()
    user = ensure_user_for_member(db, member, status="pending")
    db.commit()
    return user


def _accept(db, user, entity_id, password=PASSWORD):
    form = InviteAcceptSubmitFormInput(
        token="x", full_name="Nome Novo", primary_phone="912345678", country="PT", password=password,
        confirm_password=password)
    return execute_invite_accept(db, form, {"uid": user.id, "email": EMAIL, "entity_id": entity_id})


def _account(db, entity_id):
    return db.scalar(select(EntityUser).where(EntityUser.entity_id == entity_id))


def test_aceitar_o_convite_deixa_entrar_outra_vez(db):
    user = _invited(db, 1)
    assert isinstance(_execute_entity_login(db, EMAIL, PASSWORD, {}), LoginFailure)
    assert isinstance(_accept(db, user, 1), InviteAcceptSuccess)
    db.expire_all()
    result = _execute_entity_login(db, EMAIL, PASSWORD, {})
    assert isinstance(result, LoginSuccess) and result.user.id == user.id
    assert isinstance(_execute_entity_login(db, EMAIL, "outra-senha", {}), LoginFailure)
    person = db.scalar(select(EntityMember))
    assert (person.full_name, person.country) == ("Nome Novo", "PT")
    assert person.primary_phone == db.get(Member, user.member_id).primary_phone


def test_convite_recusado_nao_ativa(db):
    user = _invited(db, 1)
    assert isinstance(_accept(db, user, 1, password="curta"), InviteAcceptInvalid)
    account = _account(db, 1)
    assert (account.account_status, account.is_active, account.password_hash) == ("pending", False, None)


def test_a_palavra_passe_fica_so_na_entidade_do_convite(db):
    user = _invited(db, 1, 2)
    assert isinstance(_accept(db, user, 2), InviteAcceptSuccess)
    assert _account(db, 2).password_hash and _account(db, 1).password_hash is None
    assert _account(db, 1).is_active  # ativa: na outra entidade define a palavra-passe pela recuperacao


def test_registo_deixa_entrar_outra_vez(db, monkeypatch):
    monkeypatch.setattr(use_cases, "get_current_user", lambda request, session: None)
    form = SignupFormInput(
        full_name="Nova", country="PT", primary_phone="912345678", email=EMAIL, password=PASSWORD,
        confirm_password=PASSWORD, entity_id="1")
    request = SimpleNamespace(session={}, cookies={}, headers={}, query_params={})
    assert isinstance(execute_signup(db, request, form), SignupSuccess)
    db.expire_all()
    assert isinstance(_execute_entity_login(db, EMAIL, PASSWORD, {}), LoginSuccess)


def test_mudar_o_estado_vale_no_login_e_mantem_a_palavra_passe(db):
    user = _invited(db, 1)
    _accept(db, user, 1)
    for status, outcome in (("inactive", LoginFailure), ("active", LoginSuccess)):
        user.account_status = status
        mirror_account_status(db, user)
        db.commit()
        assert _account(db, 1).account_status == status
        assert isinstance(_execute_entity_login(db, EMAIL, PASSWORD, {}), outcome)


def test_reativar_nao_abre_uma_entidade_de_onde_a_pessoa_saiu(db):
    user = _invited(db, 1)
    _accept(db, user, 1)
    db.scalar(select(MemberEntity)).status = "inactive"
    mirror_account_status(db, user)
    db.commit()
    assert _account(db, 1).is_active is False


def test_o_ecra_so_leva_o_estado_a_entidade_quando_muda(db, monkeypatch):
    user = _invited(db, 1)
    _accept(db, user, 1)
    _account(db, 1).account_status, _account(db, 1).is_active = "inactive", False  # login fechado so na entidade
    db.commit()
    monkeypatch.setattr(update_handler, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setattr(update_handler, "get_current_user", lambda *a: {"id": 999, "login_email": "admin@x.pt"})
    monkeypatch.setattr(update_handler, "get_session_entity_id", lambda *a: 1)
    monkeypatch.setattr(update_handler, "is_entity_admin_v1", lambda *a, **k: True)
    monkeypatch.setattr(update_handler, "get_user_entity_permissions",
                        lambda *a, **k: {"can_manage_all_entities": True, "allowed_entity_ids": {1}})
    monkeypatch.setattr(update_handler.users_repo, "member_is_within_permissions", lambda *a, **k: True)
    monkeypatch.setattr(update_handler, "_ensure_not_last_active_admin_for_member", lambda *a, **k: (True, ""))

    def save(status):
        response = update_handler.update_user(
            request=Request({"type": "http", "method": "POST", "path": "/users/update", "headers": []}),
            user_id=str(user.id), full_name="Nome Novo", primary_phone="+351912345678", email=EMAIL, entity_id="1",
            account_status=status, return_menu="administrativo", return_admin_tab="utilizador", return_target="")
        assert response.status_code == 303 and "sucesso" in response.headers["location"]
        db.expire_all()
        return _account(db, 1).is_active

    assert save("active") is False
    assert save("inactive") is False
    assert save("active") is True
