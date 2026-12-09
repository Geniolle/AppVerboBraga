"""Fatia C: criar/atualizar conta legada gera espelho por entidade (entity_members / entity_users)."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity
from appgenesis.services.user_member import ensure_user_for_member


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Entidade Um"), Entity(id=2, name="Entidade Dois")])
    session.flush()
    yield session
    session.close()
    engine.dispose()


def _person(session, email, entities, status="active"):
    member = Member(full_name=email.split("@")[0], primary_phone="+351900000000", email=email)
    session.add(member)
    session.flush()
    for entity_id in entities:
        session.add(MemberEntity(member_id=member.id, entity_id=entity_id, status="active"))
    session.flush()
    user = ensure_user_for_member(session, member, status=status)
    session.flush()
    return member, user


def test_creates_entity_rows_per_linked_entity(db):
    _person(db, "a@x.pt", [1, 2])

    users = db.scalars(select(EntityUser).order_by(EntityUser.entity_id)).all()
    assert [(u.entity_id, u.id, u.login_email) for u in users] == [(1, 1, "a@x.pt"), (2, 1, "a@x.pt")]
    assert all(u.password_hash is None for u in users)
    assert db.scalar(select(EntityMember).where(EntityMember.entity_id == 1)).email == "a@x.pt"


def test_ids_are_sequential_per_entity(db):
    _person(db, "a@x.pt", [1])
    _person(db, "b@x.pt", [1])
    _person(db, "c@x.pt", [2])

    ids_e1 = sorted(u.id for u in db.scalars(select(EntityUser).where(EntityUser.entity_id == 1)).all())
    ids_e2 = sorted(u.id for u in db.scalars(select(EntityUser).where(EntityUser.entity_id == 2)).all())
    assert ids_e1 == [1, 2]
    assert ids_e2 == [1]


def test_running_again_does_not_duplicate(db):
    member, user = _person(db, "a@x.pt", [1])
    ensure_user_for_member(db, member, status="active")
    db.flush()

    assert db.scalars(select(EntityUser).where(EntityUser.entity_id == 1)).all().__len__() == 1
    assert db.scalars(select(EntityMember).where(EntityMember.entity_id == 1)).all().__len__() == 1


def test_inactive_link_creates_no_entity_user(db):
    member = Member(full_name="x", primary_phone="+351900000000", email="off@x.pt")
    db.add(member)
    db.flush()
    db.add(MemberEntity(member_id=member.id, entity_id=1, status="inactive"))
    db.flush()
    ensure_user_for_member(db, member, status="active")
    db.flush()

    assert db.scalars(select(EntityUser)).all() == []


def test_inactive_account_marks_entity_user_inactive(db):
    member, _ = _person(db, "a@x.pt", [1], status="active")
    ensure_user_for_member(db, member, status="inactive")
    db.flush()

    entity_user = db.get(EntityUser, (1, 1))
    assert entity_user.account_status == "inactive"
    assert entity_user.is_active is False


def test_explicit_password_is_stored_per_entity(db):
    member = Member(full_name="x", primary_phone="+351900000000", email="p@x.pt")
    db.add(member)
    db.flush()
    db.add(MemberEntity(member_id=member.id, entity_id=1, status="active"))
    db.flush()
    ensure_user_for_member(db, member, status="active", password="senha-forte-1")
    db.flush()

    assert db.get(EntityUser, (1, 1)).password_hash.startswith("pbkdf2_sha256$")


def test_legacy_link_per_entity_and_lookup_respects_entity(db):
    from appgenesis.repositories.entity_scoped_reads import get_entity_member_for_legacy

    member, _ = _person(db, "ponte@x.pt", [1, 2])

    row_e1 = get_entity_member_for_legacy(db, 1, member.id)
    row_e2 = get_entity_member_for_legacy(db, 2, member.id)
    assert row_e1 is not None and row_e1.entity_id == 1
    assert row_e2 is not None and row_e2.entity_id == 2
    assert row_e1.legacy_member_id == row_e2.legacy_member_id == member.id
    assert get_entity_member_for_legacy(db, 3, member.id) is None



def test_personal_fields_are_copied_per_entity(db):
    from datetime import date

    member, _ = _person(db, "pessoal@x.pt", [1, 2])
    member.city = "Porto"
    member.birth_date = date(1990, 5, 1)
    member.training_ebvv = True
    db.flush()
    ensure_user_for_member(db, member, status="active")
    db.flush()

    for entity_id in (1, 2):
        row = db.scalar(
            select(EntityMember).where(
                EntityMember.entity_id == entity_id, EntityMember.legacy_member_id == member.id
            )
        )
        assert row.city == "Porto"
        assert row.birth_date == date(1990, 5, 1)
        assert row.training_ebvv is True


def test_profile_custom_fields_are_copied_as_dict_when_entity_row_is_created(db):
    import json

    # Pessoa legada so com esta entidade: os campos de Meus dados sao dela aqui e sao copiados.
    member = Member(full_name="campos", primary_phone="+351900000000", email="campos@x.pt")
    member.profile_custom_fields = json.dumps({"custom_turma": "Infantil"})
    db.add(member)
    db.flush()
    db.add(MemberEntity(member_id=member.id, entity_id=1, status="active"))
    db.flush()
    ensure_user_for_member(db, member, status="active")
    db.flush()

    row = db.get(EntityMember, (1, 1))
    assert row.profile_custom_fields == {"custom_turma": "Infantil"}


def test_account_sync_keeps_meus_dados_fields_of_each_entity(db):
    import json

    # Agregado/conjuge sao da pessoa em cada entidade: a sincronizacao da conta nao os mistura.
    member, _ = _person(db, "familia@x.pt", [1, 2])
    db.get(EntityMember, (1, 1)).profile_custom_fields = {"custom_nome_do_conjuge": "Ana"}
    db.get(EntityMember, (2, 1)).profile_custom_fields = {}
    member.profile_custom_fields = json.dumps({"custom_nome_do_conjuge": "Ana"})
    db.flush()

    ensure_user_for_member(db, member, status="active")
    db.flush()

    assert db.get(EntityMember, (1, 1)).profile_custom_fields == {"custom_nome_do_conjuge": "Ana"}
    assert db.get(EntityMember, (2, 1)).profile_custom_fields == {}


def test_new_entity_row_does_not_receive_fields_from_other_entity(db):
    import json

    member, _ = _person(db, "nova@x.pt", [1])
    db.get(EntityMember, (1, 1)).profile_custom_fields = {"quantity__meu_perfil__mult_custom_nome_do_agregado": "[]"}
    member.profile_custom_fields = json.dumps({"custom_nome_do_conjuge": "Ana"})
    db.add(MemberEntity(member_id=member.id, entity_id=2, status="active"))
    db.flush()

    ensure_user_for_member(db, member, status="active")
    db.flush()

    row_two = db.scalar(
        select(EntityMember).where(EntityMember.entity_id == 2, EntityMember.legacy_member_id == member.id)
    )
    assert row_two.profile_custom_fields == {}
