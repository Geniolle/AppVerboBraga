"""Meus dados por entidade: leitura da entidade selecionada e dupla escrita so nessa entidade."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User
from appgenesis.services.entity_scoped_sync import mirror_member_to_entity
from appgenesis.services.profile import get_user_personal_data


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Entidade Um"), Entity(id=2, name="Entidade Dois")])
    session.add(Member(id=1, full_name="Pessoa Legado", primary_phone="+351900000000", email="pessoa@x.pt"))
    session.flush()
    session.add_all(
        [
            MemberEntity(member_id=1, entity_id=1, status="active"),
            MemberEntity(member_id=1, entity_id=2, status="active"),
        ]
    )
    session.add(User(id=1, member_id=1, login_email="pessoa@x.pt", password_hash="legado", account_status="active"))
    session.flush()
    session.add_all(
        [
            EntityMember(entity_id=1, id=1, legacy_member_id=1, full_name="Nome Um", email="pessoa@x.pt", address="Rua A"),
            EntityMember(entity_id=2, id=1, legacy_member_id=1, full_name="Nome Dois", email="pessoa@x.pt", address="Rua B"),
        ]
    )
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


def test_personal_data_read_uses_selected_entity(db):
    assert get_user_personal_data(db, 1, selected_entity_id=1)["full_name"] == "Nome Um"
    data_two = get_user_personal_data(db, 1, selected_entity_id=2)
    assert data_two["full_name"] == "Nome Dois"
    assert data_two["address"] == "Rua B"


def test_personal_data_read_falls_back_to_legacy_without_entity_row(db):
    db.get(EntityMember, (2, 1)).legacy_member_id = None
    db.flush()
    assert get_user_personal_data(db, 1, selected_entity_id=2)["full_name"] == "Pessoa Legado"


def test_mirror_write_changes_only_selected_entity(db):
    member = db.get(Member, 1)
    member.full_name = "Nome Novo"
    member.address = "Rua Nova"
    member.email = "novo@x.pt"
    db.get(User, 1).login_email = "novo@x.pt"
    db.flush()

    mirror_member_to_entity(db, member, 1, "pessoa@x.pt", "novo@x.pt")
    db.commit()

    one = db.get(EntityMember, (1, 1))
    two = db.get(EntityMember, (2, 1))
    assert one.full_name == "Nome Novo" and one.address == "Rua Nova" and one.email == "novo@x.pt"
    assert two.full_name == "Nome Dois" and two.address == "Rua B"
    assert db.get(EntityUser, (1, 1)).login_email == "novo@x.pt"
    assert db.get(EntityUser, (2, 1)).login_email == "pessoa@x.pt"


def test_meus_dados_save_starts_from_selected_entity_row_not_global_member():
    # Gravar Meus dados parte da pessoa NA entidade da sessao; a linha global members pode ter
    # campos (ex.: agregado) de outra entidade e nao pode ser a base.
    from pathlib import Path

    handler_text = (
        Path(__file__).resolve().parents[1] / "appgenesis" / "routes" / "profile" / "handlers" / "personal.py"
    ).read_text(encoding="utf-8")
    base_index = handler_text.index("existing_profile_fields = (")
    assert "get_entity_member_for_legacy(session, int(write_entity_id), int(member.id))" in handler_text[
        base_index - 600 : base_index
    ]
    assert "parse_member_profile_fields(json.dumps(write_entity_member.profile_custom_fields or {}))" in handler_text[
        base_index : base_index + 300
    ]
    assert "existing_profile_fields = parse_member_profile_fields(member.profile_custom_fields)" not in handler_text
