"""Fluxo de login e redefinicao de senha por entidade (E+A, docs/specs/passo4-refactor-handlers-multitenant.md, seccao 6)."""

from __future__ import annotations

import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.domains.auth.entity_login import set_entity_user_password
from appgenesis.domains.auth.use_cases import (
    LoginChoiceRequired,
    LoginFailure,
    LoginSuccess,
    _execute_entity_login,
    execute_entity_login_choice,
    resolve_password_reset_token,
)
from appgenesis.models import (
    Base,
    Entity,
    EntityMember,
    EntityUser,
    Member,
    MemberEntity,
    User,
)
from appgenesis.services.auth import (
    build_entity_login_choice_token,
    build_password_reset_token,
    parse_entity_login_choice_token,
    parse_password_reset_token,
)

EMAIL = "pessoa@x.pt"
PASSWORD = "senha-forte-1"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Entidade Um"), Entity(id=2, name="Entidade Dois")])
    session.add(Member(id=1, full_name="Pessoa Teste", primary_phone="+351900000000", email=EMAIL))
    session.flush()
    session.add_all(
        [
            MemberEntity(member_id=1, entity_id=1, status="active"),
            MemberEntity(member_id=1, entity_id=2, status="active"),
        ]
    )
    session.add(User(id=1, member_id=1, login_email=EMAIL, password_hash="legado", account_status="active"))
    session.flush()
    session.add_all([EntityMember(entity_id=1, id=1, full_name="Pessoa Teste"), EntityMember(entity_id=2, id=1, full_name="Pessoa Teste")])
    session.flush()
    session.add_all(
        [
            EntityUser(entity_id=1, id=1, member_id=1, login_email=EMAIL),
            EntityUser(entity_id=2, id=1, member_id=1, login_email=EMAIL),
        ]
    )
    session.flush()
    yield session
    session.close()
    engine.dispose()


class _FakeRequest:
    def __init__(self):
        self.session = {}


def test_single_entity_login_succeeds_with_entity_password(db):
    set_entity_user_password(db, 1, 1, PASSWORD)
    db.commit()

    result = _execute_entity_login(db, EMAIL, PASSWORD, {})

    assert isinstance(result, LoginSuccess)
    assert result.user.id == 1
    assert result.selected_entity_context["id"] == 1
    assert result.entity_user_id == 1


def test_wrong_password_is_generic_failure(db):
    set_entity_user_password(db, 1, 1, PASSWORD)
    db.commit()

    result = _execute_entity_login(db, EMAIL, "errada-123", {})

    assert isinstance(result, LoginFailure)
    assert result.status_code == 401


def test_same_password_in_two_entities_asks_choice_then_logs_into_chosen(db):
    set_entity_user_password(db, 1, 1, PASSWORD)
    set_entity_user_password(db, 2, 1, PASSWORD)
    db.commit()

    choice = _execute_entity_login(db, EMAIL, PASSWORD, {})
    assert isinstance(choice, LoginChoiceRequired)
    assert [c["entity_id"] for c in choice.choices] == [1, 2]

    chosen = execute_entity_login_choice(db, choice.token, 2, 1)
    assert isinstance(chosen, LoginSuccess)
    assert chosen.selected_entity_context["id"] == 2
    assert chosen.entity_user_id == 1


def test_choice_rejects_entity_not_in_token(db):
    set_entity_user_password(db, 1, 1, PASSWORD)
    set_entity_user_password(db, 2, 1, PASSWORD)
    db.commit()
    choice = _execute_entity_login(db, EMAIL, PASSWORD, {})
    assert isinstance(choice, LoginChoiceRequired)

    db.add(Entity(id=3, name="Entidade Tres"))
    db.flush()
    result = execute_entity_login_choice(db, choice.token, 3, 1)
    assert isinstance(result, LoginFailure)
    assert result.status_code == 400


def test_choice_token_tamper_is_rejected():
    token = build_entity_login_choice_token(EMAIL, [(1, 1, "v1"), (2, 1, "v2")])
    payload, signature = token.split(".", 1)
    assert parse_entity_login_choice_token(token) is not None
    assert parse_entity_login_choice_token(payload + "x." + signature) is None


def test_choice_token_expires(monkeypatch):
    token = build_entity_login_choice_token(EMAIL, [(1, 1, "v1"), (2, 1, "v2")])
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 11 * 60)
    assert parse_entity_login_choice_token(token) is None


def test_password_change_invalidates_pending_entity_choice(db):
    set_entity_user_password(db, 1, 1, PASSWORD)
    set_entity_user_password(db, 2, 1, PASSWORD)
    db.commit()
    choice = _execute_entity_login(db, EMAIL, PASSWORD, {})
    assert isinstance(choice, LoginChoiceRequired)

    set_entity_user_password(db, 2, 1, "nova-palavra-passe")
    db.commit()

    assert isinstance(execute_entity_login_choice(db, choice.token, 2, 1), LoginFailure)
    assert isinstance(execute_entity_login_choice(db, choice.token, 1, 1), LoginSuccess)


def test_entity_password_reset_token_round_trip_and_single_use(db):
    set_entity_user_password(db, 1, 1, PASSWORD)
    db.commit()
    eu = db.get(EntityUser, (1, 1))

    token = build_password_reset_token(
        int(eu.id), eu.login_email, eu.password_hash, entity_id=1, entity_user_id=1
    )
    payload = parse_password_reset_token(token)
    assert payload["eid"] == 1 and payload["eu"] == 1

    valid = resolve_password_reset_token(db, payload)
    assert valid.entity_user is not None and valid.entity_user.entity_id == 1

    # Depois de redefinir, a senha muda e o token antigo deixa de valer.
    set_entity_user_password(db, 1, 1, "nova-senha-2")
    db.commit()
    invalid = resolve_password_reset_token(db, payload)
    assert getattr(invalid, "entity_user", None) is None
    assert invalid.status_code == 400


def test_entity_reset_token_cannot_be_used_on_other_entity(db):
    set_entity_user_password(db, 1, 1, PASSWORD)
    db.commit()
    eu_entity1 = db.get(EntityUser, (1, 1))
    # token com fingerprint da senha da entidade 1, mas apontado a entidade 2 (senha NULL)
    token = build_password_reset_token(
        1, eu_entity1.login_email, eu_entity1.password_hash, entity_id=2, entity_user_id=1
    )
    payload = parse_password_reset_token(token)
    result = resolve_password_reset_token(db, payload)
    assert getattr(result, "entity_user", None) is None
    assert result.status_code == 400
