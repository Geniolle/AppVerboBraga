"""Email por entidade (fase F): mesmo email em entidades diferentes = pessoas/linhas diferentes;
na mesma entidade = mesma linha (so reset). Login legado desligado."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from appgenesis.domains.auth import use_cases
from appgenesis.domains.auth.schemas import LoginFormInput
from appgenesis.models import Base, Entity, Member, MemberEntity, User
from appgenesis.services.auth import upsert_user_by_email

EMAIL = "pessoa@x.pt"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Um", is_active=True), Entity(id=2, name="Dois", is_active=True)])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _upsert(db, entity_id):
    user = upsert_user_by_email(db, EMAIL, "Pessoa", "+351900000000", entity_id)
    db.commit()
    return user


def test_same_email_other_entity_creates_new_rows(db):
    first = _upsert(db, 1)
    second = _upsert(db, 2)
    assert first.id != second.id
    assert first.member_id != second.member_id
    assert db.scalar(select(func.count()).select_from(User)) == 2
    assert db.scalar(select(func.count()).select_from(Member)) == 2


def test_same_email_same_entity_reuses_row(db):
    first = _upsert(db, 1)
    again = _upsert(db, 1)
    assert again.id == first.id
    assert db.scalar(select(func.count()).select_from(User)) == 1


def test_upsert_requires_entity(db):
    with pytest.raises(ValueError):
        upsert_user_by_email(db, EMAIL, "Pessoa", "+351900000000", None)


def test_legacy_password_login_is_disabled(db):
    # utilizador legado com senha, sem senha por entidade (entity_users): nao entra
    member = Member(full_name="Pessoa", primary_phone="+351900000000", email=EMAIL)
    db.add(member)
    db.flush()
    from appgenesis.services.passwords import hash_password

    db.add(User(member_id=member.id, login_email=EMAIL, password_hash=hash_password("senha-legada-1"), account_status="active"))
    db.add(MemberEntity(member_id=member.id, entity_id=1, status="active"))
    db.commit()

    request = SimpleNamespace(session={})
    form = LoginFormInput(email=EMAIL, password="senha-legada-1", entity_id="", login_mode="login")
    result = use_cases.execute_login(db, request, form)
    assert isinstance(result, use_cases.LoginFailure)
    assert result.status_code == 401
