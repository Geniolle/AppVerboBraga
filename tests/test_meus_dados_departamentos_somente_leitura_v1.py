"""Multiplicar de Meus dados com opcao Somente leitura: itens vindos de entity_department_memberships."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntitySequence
from appgenesis.services import department_memberships as dm
from appgenesis.services.process_settings.quantity_field_service import (
    normalize_menu_process_quantity_fields,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for table in (Department.__table__, EntityDepartmentMembership.__table__, EntitySequence.__table__):
        table.create(engine)
    with sessionmaker(bind=engine)() as session:
        session.add_all(
            [
                Department(id=1, entity_id=1, name="Crianças", is_active=True),
                Department(id=2, entity_id=1, name="Louvor", is_active=True),
            ]
        )
        session.add_all(
            [
                EntityDepartmentMembership(
                    entity_id=1, id=1, entity_member_id=98, department_id=1,
                    role_name="Colaborador", is_active=True,
                ),
                EntityDepartmentMembership(
                    entity_id=1, id=2, entity_member_id=98, department_id=2,
                    role_name="Colaborador", is_active=True,
                ),
            ]
        )
        session.flush()
        yield session


def test_regra_so_leitura_e_mantida_na_normalizacao():
    rules = normalize_menu_process_quantity_fields([
        {
            "key": "mult_custom_departamento", "label": "Departamento", "mode": "multiply",
            "repeated_field_keys": ["custom_departamento", "custom_funcao"],
            "read_only_source": "contactos_departamentos",
        },
        {
            "key": "mult_outra", "label": "Outra", "mode": "multiply",
            "repeated_field_keys": ["custom_outra"], "read_only_source": "fonte_inventada",
        },
    ])
    assert rules[0]["read_only_source"] == "contactos_departamentos"
    assert rules[1]["read_only_source"] == ""


def test_itens_de_leitura_uma_linha_por_departamento(db):
    items = dm.build_department_rule_items(
        db, entity_id=1, entity_member_id=98,
        repeated_field_keys=["custom_departamento", "custom_funcao"],
    )
    assert items == [
        {"membership_id": "1", "department_id": "1", "scale_link_id": "", "custom_departamento": "Crianças", "custom_funcao": "Colaborador"},
        {"membership_id": "2", "department_id": "2", "scale_link_id": "", "custom_departamento": "Louvor", "custom_funcao": "Colaborador"},
    ]


def test_itens_de_leitura_isolados_por_entidade(db):
    items = dm.build_department_rule_items(
        db, entity_id=2, entity_member_id=98,
        repeated_field_keys=["custom_departamento", "custom_funcao"],
    )
    assert items == []


def test_itens_vazios_sem_pessoa_ou_sem_dois_campos(db):
    assert dm.build_department_rule_items(
        db, entity_id=1, entity_member_id=None, repeated_field_keys=["a", "b"]
    ) == []
    assert dm.build_department_rule_items(
        db, entity_id=1, entity_member_id=98, repeated_field_keys=["custom_departamento"]
    ) == []


def test_grupo_multiplicar_grava_e_preserva_somente_leitura():
    from appgenesis.services.process_settings.additional_field_service import _sync_multiply_group_rule_v1

    config = {"process_quantity_fields": []}
    _sync_multiply_group_rule_v1(config, "custom_departamento", "Departamento",
                                 ["custom_departamento", "custom_funcao"], True, "", None,
                                 "contactos_departamentos")
    assert config["process_quantity_fields"][0]["read_only_source"] == "contactos_departamentos"

    # Sem opcao enviada: preserva a gravada.
    _sync_multiply_group_rule_v1(config, "custom_departamento", "Departamento",
                                 ["custom_departamento", "custom_funcao"], True, "")
    assert config["process_quantity_fields"][0]["read_only_source"] == "contactos_departamentos"

    # Desmarcada (""): deixa de ser so leitura.
    _sync_multiply_group_rule_v1(config, "custom_departamento", "Departamento",
                                 ["custom_departamento", "custom_funcao"], True, "", None, "")
    assert config["process_quantity_fields"][0]["read_only_source"] == ""


def test_campo_que_entra_em_grupo_perde_regra_propria():
    from appgenesis.services.process_settings.additional_field_service import _sync_multiply_group_rule_v1

    config = {"process_quantity_fields": []}
    _sync_multiply_group_rule_v1(config, "custom_funcao", "Cargo", ["custom_funcao"], True, "")
    assert [rule["key"] for rule in config["process_quantity_fields"]] == ["mult_custom_funcao"]

    _sync_multiply_group_rule_v1(config, "custom_departamento", "Departamento",
                                 ["custom_departamento", "custom_funcao"], True, "", None, "contactos_departamentos")
    _sync_multiply_group_rule_v1(config, "custom_funcao", "Cargo", ["custom_funcao"], False, "")
    assert [rule["key"] for rule in config["process_quantity_fields"]] == ["mult_custom_departamento"]
