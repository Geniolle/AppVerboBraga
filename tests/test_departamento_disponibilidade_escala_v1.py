"""Disponibilidade e ligacao de escala por linha de departamento (entity_department_memberships)."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember, EntitySequence
from appgenesis.services import department_memberships as dm
from appgenesis.services.process_settings.quantity_field_service import (
    normalize_menu_process_quantity_fields,
)

DEPT, ROLE, AVAIL, LINK = "custom_departamento", "custom_funcao", "custom_disponibilidade_mensal", "custom_ligacao_de_escala"
KEYS = [DEPT, ROLE, AVAIL, LINK]


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for table in (
        Department.__table__,
        EntityMember.__table__,
        EntityDepartmentMembership.__table__,
        EntitySequence.__table__,
    ):
        table.create(engine)
    with sessionmaker(bind=engine)() as session:
        session.add_all(
            [
                Department(id=1, entity_id=1, name="Crianças", is_active=True),
                Department(id=2, entity_id=1, name="Louvor", is_active=True),
                Department(id=3, entity_id=2, name="Louvor", is_active=True),
            ]
        )
        session.add_all(
            [
                EntityMember(id=98, entity_id=1, full_name="Colaborador Teste"),
                EntityMember(id=97, entity_id=1, full_name="Líder Teste"),
                EntityMember(id=50, entity_id=2, full_name="Outra Entidade"),
            ]
        )
        session.add_all(
            [
                EntityDepartmentMembership(entity_id=1, id=1, entity_member_id=98, department_id=1, role_name="Colaborador", is_active=True),
                EntityDepartmentMembership(entity_id=1, id=2, entity_member_id=98, department_id=2, role_name="Colaborador", is_active=True),
                EntityDepartmentMembership(entity_id=1, id=3, entity_member_id=97, department_id=2, role_name="Líder", is_active=True),
                EntityDepartmentMembership(entity_id=2, id=4, entity_member_id=50, department_id=3, role_name="Colaborador", is_active=True),
            ]
        )
        session.flush()
        yield session


def test_regra_guarda_campos_so_leitura_por_campo():
    rules = normalize_menu_process_quantity_fields([
        {
            "key": "mult_custom_departamento", "label": "Departamento", "mode": "multiply",
            "repeated_field_keys": KEYS, "read_only_source": "contactos_departamentos",
            "read_only_fields": [DEPT, ROLE, "campo_inventado"],
        },
    ])
    assert rules[0]["read_only_fields"] == [DEPT, ROLE]


def test_itens_trazem_disponibilidade_e_nome_da_ligacao(db):
    own = db.get(EntityDepartmentMembership, (1, 1))
    own.availability = "3 dias por mês"
    own.scale_link_entity_member_id = 97
    db.flush()
    items = dm.build_department_rule_items(db, entity_id=1, entity_member_id=98, repeated_field_keys=KEYS)
    assert items[0] == {
        "membership_id": "1", "department_id": "1", "scale_link_id": "97",
        DEPT: "Crianças", ROLE: "Colaborador", AVAIL: "3 dias por mês", LINK: "Líder Teste",
    }
    assert items[1][AVAIL] == "" and items[1][LINK] == ""


def test_pessoa_grava_so_disponibilidade_da_propria_linha(db):
    dm.save_department_row_preferences(
        db, entity_id=1, entity_member_id=98,
        rows=[{"membership_id": 1, "availability": "1 dia por mês"}],
    )
    assert db.get(EntityDepartmentMembership, (1, 1)).availability == "1 dia por mês"
    assert db.get(EntityDepartmentMembership, (1, 2)).availability is None


def test_linha_de_outra_pessoa_e_recusada(db):
    with pytest.raises(PermissionError):
        dm.save_department_row_preferences(
            db, entity_id=1, entity_member_id=98,
            rows=[{"membership_id": 3, "availability": "x"}],
        )


def test_ligacao_e_simetrica_no_mesmo_departamento(db):
    dm.save_department_row_preferences(
        db, entity_id=1, entity_member_id=98,
        rows=[{"membership_id": 2, "scale_link_entity_member_id": 97}],
    )
    assert db.get(EntityDepartmentMembership, (1, 2)).scale_link_entity_member_id == 97
    assert db.get(EntityDepartmentMembership, (1, 3)).scale_link_entity_member_id == 98


def test_ligacao_so_com_quem_serve_no_mesmo_departamento(db):
    with pytest.raises(ValueError):
        dm.save_department_row_preferences(
            db, entity_id=1, entity_member_id=98,
            rows=[{"membership_id": 1, "scale_link_entity_member_id": 97}],
        )


def test_ligacao_nao_cruza_entidades(db):
    with pytest.raises(ValueError):
        dm.save_department_row_preferences(
            db, entity_id=1, entity_member_id=98,
            rows=[{"membership_id": 2, "scale_link_entity_member_id": 50}],
        )


def test_ligacao_nao_pode_ser_a_propria_pessoa(db):
    with pytest.raises(ValueError):
        dm.save_department_row_preferences(
            db, entity_id=1, entity_member_id=98,
            rows=[{"membership_id": 2, "scale_link_entity_member_id": 98}],
        )


def test_opcoes_pessoas_do_mesmo_departamento_sem_a_propria_pessoa(db):
    options = dm.list_department_member_options(db, entity_id=1, exclude_member_id=98)
    assert options == [
        {"value": "97", "label": "Líder Teste", "status": "active", "departments": "2"},
    ]


def test_opcoes_pessoas_do_mesmo_departamento_isoladas_por_entidade(db):
    options = dm.list_department_member_options(db, entity_id=2, exclude_member_id=None)
    assert [option["value"] for option in options] == ["50"]


def test_editor_grava_so_campos_editaveis_com_payload_do_formulario(db):
    import json

    from appgenesis.routes.profile.handlers.personal import _save_department_source_rule_v1

    rule = {
        "key": "mult_custom_departamento",
        "repeated_field_keys": KEYS,
        "read_only_fields": [DEPT, ROLE],
        "read_only_source": "contactos_departamentos",
    }
    payload = json.dumps([
        {"membership_id": "2", AVAIL: "3 dias por mês", LINK: "97", DEPT: "Hackeado", ROLE: "Líder"},
    ])
    member = db.get(EntityMember, (1, 98))
    _save_department_source_rule_v1(
        db, member, rule, {"process_quantity_payload__mult_custom_departamento": payload}
    )
    row = db.get(EntityDepartmentMembership, (1, 2))
    assert row.availability == "3 dias por mês"
    assert row.scale_link_entity_member_id == 97
    assert db.get(EntityDepartmentMembership, (1, 3)).scale_link_entity_member_id == 98
    assert row.role_name == "Colaborador"
    assert db.get(Department, 2).name == "Louvor"


def test_ligacao_oculta_mantem_se_ao_gravar_disponibilidade(db):
    """Solteiro: Ligação de escala oculta. O formulario envia-a vazia e o valor gravado (dos dois lados) fica."""
    import json

    from appgenesis.routes.profile.handlers.personal import _save_department_source_rule_v1

    dm.save_department_row_preferences(
        db, entity_id=1, entity_member_id=98,
        rows=[{"membership_id": 2, "scale_link_entity_member_id": 97}],
    )
    rule = {
        "key": "mult_custom_departamento",
        "repeated_field_keys": KEYS,
        "read_only_fields": [DEPT, ROLE],
        "read_only_source": "contactos_departamentos",
    }
    form = {"process_quantity_payload__mult_custom_departamento": json.dumps([{"membership_id": "2", AVAIL: "2 vezes ao mês"}])}
    member = db.get(EntityMember, (1, 98))

    _save_department_source_rule_v1(db, member, rule, form, {LINK})
    row = db.get(EntityDepartmentMembership, (1, 2))
    assert row.availability == "2 vezes ao mês"
    assert row.scale_link_entity_member_id == 97
    assert db.get(EntityDepartmentMembership, (1, 3)).scale_link_entity_member_id == 98

    # Visivel e vazia: continua a poder limpar-se.
    _save_department_source_rule_v1(db, member, rule, form)
    assert row.scale_link_entity_member_id is None


def test_departamento_oculto_nao_grava_nada(db):
    import json

    from appgenesis.routes.profile.handlers.personal import _save_department_source_rule_v1

    rule = {"key": "mult_custom_departamento", "repeated_field_keys": KEYS, "read_only_fields": [DEPT, ROLE]}
    form = {"process_quantity_payload__mult_custom_departamento": json.dumps([{"membership_id": "2", AVAIL: "x"}])}
    _save_department_source_rule_v1(db, db.get(EntityMember, (1, 98)), rule, form, {DEPT})
    assert db.get(EntityDepartmentMembership, (1, 2)).availability is None
