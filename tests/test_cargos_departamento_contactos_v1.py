"""Contactos: o lider atribui a cada pessoa os cargos registados no departamento (fonte Cargos do departamento)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from appgenesis.models import SidebarMenuSetting
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember, EntitySequence
from appgenesis.services import contactos_view as cv
from appgenesis.services import department_memberships as dm

DEPT, ROLE, FUNCS, AVAIL = "custom_departamento", "custom_funcao", "custom_posicoes", "custom_disponibilidade_mensal"
KEYS = [DEPT, ROLE, FUNCS, AVAIL]
FIELDS = [
    {"key": DEPT, "field_type": "list", "list_source_type": "active_departments"},
    {"key": ROLE, "field_type": "list", "list_source_type": "manual"},
    {"key": FUNCS, "field_type": "list", "list_source_type": "department_roles"},
    {"key": AVAIL, "field_type": "text"},
]
RULE = {"key": "departamento_cargo", "mode": "multiply", "repeated_field_keys": KEYS}
STORAGE = "quantity__sessoes__mult_custom_cargo"
LEADER, PERSON = 97, 98


def _roles(*names):
    return json.dumps({STORAGE: json.dumps([{"custom_cargo": name} for name in names])})


@pytest.fixture()
def db(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for model in (Department, EntityMember, EntityDepartmentMembership, EntitySequence, SidebarMenuSetting):
        model.__table__.create(engine)
    sessoes = {
        "process_quantity_fields": [
            {"key": "mult_custom_cargo", "mode": "multiply", "header_key": "custom_departamentos",
             "repeated_field_keys": ["custom_cargo"]}
        ]
    }
    monkeypatch.setattr("appgenesis.menu_settings._active_owner_entity_id", lambda session: None)
    with sessionmaker(bind=engine)() as session:
        session.add_all([
            Department(id=1, entity_id=1, name="Crianças", is_active=True, dynamic_values=_roles("Professor(a)", "Monitor(a)")),
            Department(id=2, entity_id=1, name="Louvor", is_active=True, dynamic_values=_roles("Bateria", "Baixo")),
            Department(id=3, entity_id=2, name="Louvor", is_active=True, dynamic_values=_roles("Harpa")),
            EntityMember(id=PERSON, entity_id=1, full_name="Pessoa", email="p@x.invalid"),
            EntityMember(id=LEADER, entity_id=1, full_name="Líder", email="l@x.invalid"),
            EntityDepartmentMembership(entity_id=1, id=1, entity_member_id=PERSON, department_id=2, role_name="Colaborador", availability="1 dia"),
            EntityDepartmentMembership(entity_id=1, id=2, entity_member_id=PERSON, department_id=1, role_name="Colaborador"),
            EntityDepartmentMembership(entity_id=1, id=3, entity_member_id=LEADER, department_id=2, role_name="Líder"),
            SidebarMenuSetting(entity_id=1, menu_key="sessoes", menu_label="Definições", menu_config=json.dumps(sessoes)),
            SidebarMenuSetting(entity_id=1, menu_key="membresia", menu_label="Contactos",
                               menu_config=json.dumps({"additional_fields": FIELDS, "process_quantity_fields": [RULE]})),
        ])
        session.flush()
        yield session


def _row(department, funcs, role="Colaborador"):
    return {DEPT: department, ROLE: role, FUNCS: funcs}


def _save(db, rows, actor=LEADER, manage=False):
    return cv.update_contacto(
        db, entity_id=1, record_id=f"p{PERSON}", values={"departamento_cargo": json.dumps(rows)},
        actor_entity_member_id=actor, can_manage_departments=manage,
    )


def _positions(db, membership_id=1):
    return db.get(EntityDepartmentMembership, (1, membership_id)).positions


def test_opcoes_vem_do_departamento_e_da_entidade(db):
    assert dm.list_department_roles(db, entity_id=1) == {
        "Crianças": ["Professor(a)", "Monitor(a)"], "Louvor": ["Bateria", "Baixo"],
    }


def test_lider_atribui_varios_cargos_e_a_disponibilidade_mantem_se(db):
    assert _save(db, [_row("Louvor", "Bateria · Baixo"), _row("Crianças", "")])
    assert _positions(db) == ["Bateria", "Baixo"]
    assert db.get(EntityDepartmentMembership, (1, 1)).availability == "1 dia"
    record = cv.get_contacto(db, entity_id=1, record_id=f"p{PERSON}")
    items = json.loads(record["values"]["departamento_cargo"])
    assert items[1] == {**_row("Louvor", "Bateria · Baixo"), AVAIL: "1 dia"}
    assert "Louvor — Colaborador — Bateria · Baixo" in record["values"][DEPT]


def test_lider_nao_atribui_noutro_departamento(db):
    with pytest.raises(PermissionError):
        _save(db, [_row("Louvor", ""), _row("Crianças", "Monitor(a)")])
    _save(db, [_row("Louvor", ""), _row("Crianças", "Monitor(a)")], manage=True)
    assert _positions(db, 2) == ["Monitor(a)"]


def test_cargo_de_outro_departamento_ou_inventado_e_recusado(db):
    for name in ("Professor(a)", "Harpa", "Inventado"):
        with pytest.raises(ValueError, match="não existe nos cargos do departamento Louvor"):
            _save(db, [_row("Louvor", name), _row("Crianças", "")])


def test_cargo_retirado_da_lista_mantem_se_ate_o_lider_o_tirar(db):
    _save(db, [_row("Louvor", "Bateria"), _row("Crianças", "")])
    db.get(Department, 2).dynamic_values = _roles("Baixo")
    db.flush()
    _save(db, [_row("Louvor", "Bateria · Baixo"), _row("Crianças", "")])
    assert _positions(db) == ["Bateria", "Baixo"]
    _save(db, [_row("Louvor", ""), _row("Crianças", "")])
    assert _positions(db) is None


def test_linha_nova_grava_logo_os_cargos_e_reativada_nao_traz_os_antigos(db):
    _save(db, [_row("Louvor", "Bateria"), _row("Crianças", "")])
    _save(db, [_row("Crianças", "")])
    _save(db, [_row("Louvor", ""), _row("Crianças", "")])
    assert _positions(db) is None
    _save(db, [_row("Louvor", "Baixo", "Auxiliar"), _row("Louvor", ""), _row("Crianças", "")])
    rows = dm.list_member_department_rows(db, entity_id=1, entity_member_id=PERSON)
    assert [(row["role_name"], row["positions"]) for row in rows if row["department_name"] == "Louvor"] == [
        ("Auxiliar", ["Baixo"]), ("Colaborador", []),
    ]


def test_sem_o_campo_configurado_nada_muda(db):
    _save(db, [_row("Louvor", "Bateria"), _row("Crianças", "")])
    setting = db.query(SidebarMenuSetting).filter_by(menu_key="membresia").one()
    setting.menu_config = json.dumps(
        {"additional_fields": FIELDS, "process_quantity_fields": [{**RULE, "repeated_field_keys": [DEPT, ROLE]}]}
    )
    db.flush()
    _save(db, [{DEPT: "Louvor", ROLE: "Colaborador"}, {DEPT: "Crianças", ROLE: "Colaborador"}])
    assert _positions(db) == ["Bateria"]
    items = json.loads(cv.get_contacto(db, entity_id=1, record_id=f"p{PERSON}")["values"]["departamento_cargo"])
    assert items[1] == {DEPT: "Louvor", ROLE: "Colaborador"}


def test_meus_dados_mostra_os_cargos_e_nao_os_grava(db):
    from appgenesis.routes.profile.handlers.personal import _save_department_source_rule_v1

    _save(db, [_row("Louvor", "Bateria"), _row("Crianças", "")])
    keys, funcs = dm.split_department_rule_keys(KEYS, FIELDS)
    assert (keys, funcs) == ([DEPT, ROLE, AVAIL], FUNCS)
    items = dm.build_department_rule_items(
        db, entity_id=1, entity_member_id=PERSON, repeated_field_keys=keys, positions_field=funcs
    )
    assert (items[1][FUNCS], items[1][AVAIL]) == ("Bateria", "1 dia")
    payload = json.dumps([{"membership_id": "1", FUNCS: "Baixo", AVAIL: "3 dias"}])
    _save_department_source_rule_v1(
        db, db.get(EntityMember, (1, PERSON)), RULE, {"process_quantity_payload__departamento_cargo": payload}, fields=FIELDS
    )
    assert _positions(db) == ["Bateria"]
    assert db.get(EntityDepartmentMembership, (1, 1)).availability == "3 dias"
