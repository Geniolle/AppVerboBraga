"""Isolamento multi-tenant ao nivel da BD (fase 0, docs/specs/modelo-dados-multi-tenant.md).

Garante por constraints (FK compostas, unicidades, checks) que:
- o mesmo e-mail pode existir em entidades diferentes, nunca duas vezes na mesma entidade;
- o id de utilizador repete-se entre entidades, nunca dentro da mesma;
- uma funcao ou pessoa de outra entidade nao pode ser ligada a um utilizador.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, EntityMember, EntityUser, EntityUserRole, Role


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Entidade 1"), Entity(id=2, name="Entidade 2")])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _member(session, entity_id, member_id, name="Pessoa"):
    session.add(EntityMember(entity_id=entity_id, id=member_id, full_name=name))
    session.flush()


def _user(session, entity_id, user_id, member_id, email):
    session.add(EntityUser(entity_id=entity_id, id=user_id, member_id=member_id, login_email=email))
    session.flush()


def test_same_email_allowed_in_different_entities(db):
    _member(db, 1, 1)
    _member(db, 2, 1)
    _user(db, 1, 1, 1, "pessoa@x.pt")
    _user(db, 2, 1, 1, "pessoa@x.pt")
    db.commit()


def test_same_email_rejected_inside_same_entity(db):
    _member(db, 1, 1)
    _member(db, 1, 2)
    _user(db, 1, 1, 1, "pessoa@x.pt")
    with pytest.raises(IntegrityError):
        _user(db, 1, 2, 2, "pessoa@x.pt")


def test_user_id_repeats_across_entities_not_within(db):
    _member(db, 1, 1)
    _member(db, 1, 2)
    _member(db, 2, 1)
    _user(db, 1, 1, 1, "a@x.pt")
    _user(db, 2, 1, 1, "b@x.pt")
    with pytest.raises(IntegrityError):
        _user(db, 1, 1, 2, "c@x.pt")


def test_member_of_other_entity_cannot_back_user(db):
    _member(db, 2, 5)
    with pytest.raises(IntegrityError):
        _user(db, 1, 1, 5, "a@x.pt")


def test_login_email_must_be_lowercase(db):
    _member(db, 1, 1)
    with pytest.raises(IntegrityError):
        _user(db, 1, 1, 1, "Pessoa@X.pt")


def test_role_of_other_entity_cannot_be_assigned(db):
    _member(db, 1, 1)
    _user(db, 1, 1, 1, "a@x.pt")
    role_other = Role(entity_id=2, name="Função 2")
    db.add(role_other)
    db.flush()
    db.add(EntityUserRole(entity_id=1, entity_user_id=1, role_id=role_other.id))
    with pytest.raises(IntegrityError):
        db.flush()
