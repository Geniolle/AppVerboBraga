"""Login por entidade: senha e escolha de entidade (docs/specs/modelo-dados-multi-tenant.md, seccao 6)."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.domains.auth.entity_login import (
    authenticate_entity_login,
    set_entity_user_password,
)
from appgenesis.models import Base, Entity, EntityMember, EntityUser


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Entidade 1"), Entity(id=2, name="Entidade 2")])
    session.flush()
    session.add_all([EntityMember(entity_id=1, id=1), EntityMember(entity_id=2, id=1)])
    session.flush()
    session.add_all(
        [
            EntityUser(entity_id=1, id=1, member_id=1, login_email="pessoa@x.pt"),
            EntityUser(entity_id=2, id=1, member_id=1, login_email="pessoa@x.pt"),
        ]
    )
    session.flush()
    yield session
    session.close()
    engine.dispose()


def test_user_without_password_cannot_login(db):
    assert authenticate_entity_login(db, "pessoa@x.pt", "qualquer").user is None


def test_password_is_per_entity(db):
    set_entity_user_password(db, 1, 1, "senha-um")
    set_entity_user_password(db, 2, 1, "senha-dois")
    db.commit()

    result = authenticate_entity_login(db, "pessoa@x.pt", "senha-um")
    assert result.user is not None and result.user.entity_id == 1
    assert result.choices == []

    result = authenticate_entity_login(db, "pessoa@x.pt", "senha-dois")
    assert result.user is not None and result.user.entity_id == 2


def test_same_password_in_two_entities_returns_choice(db):
    set_entity_user_password(db, 1, 1, "igual")
    set_entity_user_password(db, 2, 1, "igual")
    db.commit()

    result = authenticate_entity_login(db, "PESSOA@x.pt", "igual")
    assert result.user is None
    assert [u.entity_id for u in result.choices] == [1, 2]


def test_wrong_password_reveals_no_entity(db):
    set_entity_user_password(db, 1, 1, "senha-um")
    set_entity_user_password(db, 2, 1, "senha-dois")
    db.commit()

    result = authenticate_entity_login(db, "pessoa@x.pt", "errada")
    assert result.user is None and result.choices == []


def test_inactive_entity_user_not_offered(db):
    set_entity_user_password(db, 1, 1, "igual")
    set_entity_user_password(db, 2, 1, "igual")
    db.get(EntityUser, (2, 1)).is_active = False
    db.commit()

    result = authenticate_entity_login(db, "pessoa@x.pt", "igual")
    assert result.user is not None and result.user.entity_id == 1


def test_inactive_entity_not_offered(db):
    set_entity_user_password(db, 1, 1, "igual")
    set_entity_user_password(db, 2, 1, "igual")
    db.get(Entity, 2).is_active = False
    db.commit()

    result = authenticate_entity_login(db, "pessoa@x.pt", "igual")
    assert result.user is not None and result.user.entity_id == 1


def test_set_password_rejects_other_entity_user(db):
    with pytest.raises(LookupError):
        set_entity_user_password(db, 3, 1, "senha")
