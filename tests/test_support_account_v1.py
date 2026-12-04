"""Conta de suporte Genesis por entidade legado: criada, inativa, protegida e com backfill."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, User, UserAccountStatus
from appgenesis.models.entity_scoped import EntityUser
from appgenesis.services.support_account import (
    backfill_support_accounts,
    ensure_support_account,
    get_support_account,
    is_support_account_email,
    support_login_email,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = Session(engine)
    yield session
    session.close()
    engine.dispose()


def _entity(session: Session, entity_id: int, number: int, name: str) -> Entity:
    entity = Entity(id=entity_id, entity_number=number, name=name, is_active=True, profile_scope="legado")
    session.add(entity)
    session.flush()
    return entity


def test_support_account_is_created_inactive_and_cannot_login(db):
    entity = _entity(db, 1, 1001, "Verbo Braga")
    user = ensure_support_account(db, entity)
    db.commit()

    assert user.login_email == support_login_email(1001)
    assert is_support_account_email(user.login_email)
    assert user.account_status == UserAccountStatus.INACTIVE.value
    assert user.system_type == "legado"
    entity_user = db.query(EntityUser).filter(EntityUser.entity_id == 1, EntityUser.login_email == user.login_email).one()
    assert entity_user.is_active is False


def test_ensure_is_idempotent(db):
    entity = _entity(db, 1, 1001, "Verbo Braga")
    first = ensure_support_account(db, entity)
    db.commit()
    second = ensure_support_account(db, entity)
    db.commit()
    assert first.id == second.id
    assert db.query(User).filter(User.login_email.like("%@suporte.genesis.invalid")).count() == 1


def test_backfill_creates_one_account_per_existing_entity(db):
    _entity(db, 1, 1001, "Verbo Braga")
    _entity(db, 2, 1002, "Outra")
    ensure_support_account(db, db.get(Entity, 1))
    db.commit()

    assert backfill_support_accounts(db) == 1
    assert get_support_account(db, 2) is not None
    assert backfill_support_accounts(db) == 0


def test_only_support_domain_is_protected():
    assert is_support_account_email("suporte.1001@suporte.genesis.invalid") is True
    assert is_support_account_email("Suporte.1001@Suporte.Genesis.invalid") is True
    assert is_support_account_email("ana@verbo.pt") is False
