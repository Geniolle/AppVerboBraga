"""Abas e campos criados por entidade (tabelas entity_menus, entity_menu_fields, entity_member_field_values).

Garante por constraints: aba/campo/valor pertencem so a uma entidade; sem limite de abas.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.models import (
    Base,
    Entity,
    EntityMember,
    EntityMemberFieldValue,
    EntityMenu,
    EntityMenuField,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Entity(id=1, name="Um"), Entity(id=2, name="Dois")])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def test_many_menus_per_entity_and_same_key_in_other_entity(db):
    for i in range(20):
        db.add(EntityMenu(entity_id=1, menu_key=f"aba_{i}", label=f"Aba {i}"))
    db.add(EntityMenu(entity_id=2, menu_key="aba_0", label="Aba 0 da outra"))
    db.commit()
    assert db.query(EntityMenu).filter_by(entity_id=1).count() == 20


def test_duplicate_menu_key_in_same_entity_rejected(db):
    db.add(EntityMenu(entity_id=1, menu_key="ensaio", label="Ensaio"))
    db.commit()
    db.add(EntityMenu(entity_id=1, menu_key="ensaio", label="Outra"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_field_must_belong_to_menu_of_same_entity(db):
    db.add(EntityMenu(entity_id=1, menu_key="ausencias", label="Ausencias"))
    db.commit()
    # campo da entidade 2 apontando para aba da entidade 1: proibido
    db.add(EntityMenuField(entity_id=2, menu_key="ausencias", field_key="data", label="Data"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_value_must_point_to_field_and_person_of_same_entity(db):
    db.add(EntityMenu(entity_id=1, menu_key="ensaio", label="Ensaio"))
    db.add(EntityMenuField(entity_id=1, menu_key="ensaio", field_key="responsavel", label="Responsavel"))
    db.add(EntityMember(entity_id=1, id=1, full_name="Pessoa"))
    db.commit()
    db.add(EntityMemberFieldValue(entity_id=1, entity_member_id=1, menu_key="ensaio", field_key="responsavel", value="Ana"))
    db.commit()

    # pessoa da entidade 2 com campo da entidade 1: proibido
    db.add(EntityMember(entity_id=2, id=1, full_name="Outra"))
    db.commit()
    db.add(EntityMemberFieldValue(entity_id=2, entity_member_id=1, menu_key="ensaio", field_key="responsavel", value="X"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_new_field_needs_no_schema_change(db):
    db.add(EntityMenu(entity_id=1, menu_key="ensaio", label="Ensaio"))
    db.add(EntityMenuField(entity_id=1, menu_key="ensaio", field_key="novo_campo", label="Novo", field_type="number"))
    db.commit()
    assert db.get(EntityMenuField, (1, "ensaio", "novo_campo")).field_type == "number"
