"""Fatia B: leituras por entidade. Ator so ve utilizadores ligados a entidade selecionada."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User
from appgenesis.repositories.entity_scoped_reads import (
    count_entity_users,
    get_entity_user,
    get_entity_user_by_email,
    get_user_scoped,
    list_entity_users,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Um"), Entity(id=2, name="Dois")])
    session.add_all(
        [
            Member(id=1, full_name="Ana", primary_phone="+351900000001", email="ana@x.pt"),
            Member(id=2, full_name="Bruno", primary_phone="+351900000002", email="bruno@x.pt"),
        ]
    )
    session.flush()
    session.add_all(
        [
            MemberEntity(member_id=1, entity_id=1, status="active"),
            MemberEntity(member_id=2, entity_id=2, status="active"),
        ]
    )
    session.add_all(
        [
            User(id=1, member_id=1, login_email="ana@x.pt", password_hash="x", account_status="active"),
            User(id=2, member_id=2, login_email="bruno@x.pt", password_hash="x", account_status="active"),
        ]
    )
    session.add_all(
        [
            EntityMember(entity_id=1, id=1, full_name="Ana", email="ana@x.pt"),
            EntityMember(entity_id=2, id=1, full_name="Bruno", email="bruno@x.pt"),
            EntityMember(entity_id=2, id=2, full_name="Outra", email="outra@x.pt"),
        ]
    )
    session.flush()
    session.add_all(
        [
            EntityUser(entity_id=1, id=1, member_id=1, login_email="ana@x.pt"),
            EntityUser(entity_id=2, id=1, member_id=1, login_email="ana@x.pt"),
            EntityUser(entity_id=2, id=2, member_id=2, login_email="outra@x.pt"),
        ]
    )
    session.flush()
    yield session
    session.close()
    engine.dispose()


ACTOR_ENTITY_1 = {"can_manage_tenant_structure": False, "allowed_entity_ids": {1}}


def test_user_of_other_entity_is_not_visible(db):
    assert get_user_scoped(db, 2, 1, ACTOR_ENTITY_1) is None


def test_user_of_selected_entity_is_visible(db):
    user = get_user_scoped(db, 1, 1, ACTOR_ENTITY_1)
    assert user is not None and user.id == 1


def test_no_selected_entity_fails_closed(db):
    assert get_user_scoped(db, 1, None, ACTOR_ENTITY_1) is None


def test_owner_keeps_account_management_across_entities(db):
    owner = {"can_manage_tenant_structure": True}
    assert get_user_scoped(db, 2, None, owner) is not None


def test_same_email_resolves_per_entity(db):
    assert get_entity_user_by_email(db, 1, "ana@x.pt").entity_id == 1
    assert get_entity_user_by_email(db, 2, "ana@x.pt").entity_id == 2


def test_entity_user_by_id_requires_entity(db):
    assert get_entity_user(db, 1, 2) is None
    assert get_entity_user(db, 2, 2) is not None


def test_list_and_count_are_per_entity(db):
    assert [u.id for u in list_entity_users(db, 2)] == [1, 2]
    assert count_entity_users(db, 1) == 1
    assert count_entity_users(db, 2) == 2
