"""Lugares e Incompatibilidades da escala: menus em lista, criados por configuração, com as regras no servidor."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.datastructures import FormData

from appgenesis.dynamic_process_layout import resolve_dynamic_process_layout_config
from appgenesis.models import Entity, EntityMenuData, SidebarMenuSetting
from appgenesis.models.department import Department
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1, DepartmentRecordScope
from appgenesis.services.process_records_service import list_process_records

# scripts/ nao esta no caminho do pytest: carrega-se pelo ficheiro.
_spec = importlib.util.spec_from_file_location(
    "menu_lugares_escala_v1", Path(__file__).resolve().parents[1] / "scripts" / "menu_lugares_escala_v1.py"
)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

SLOTS, CONFLICTS = "lugares_da_escala", "incompatibilidades_da_escala"
DEPT, ROLE, ROOM = "custom_departamento", "custom_funcao", "custom_sala"
DAY, WEEK, QUANTITY = "custom_dia_da_semana", "custom_semana_do_mes", "custom_quantidade"
REACH, OTHER = "custom_incompativel_com", "custom_funcao_incompativel"


def _list(key, label, source, **extra):
    return {"key": key, "label": label, "field_type": "list", "list_source_type": source, "header_key": "__auto__", **extra}


SCALE = {
    "sidebar_section": "igreja",
    "visibility_scopes": ["owner", "legado"],
    "additional_fields": [
        {"key": "custom_atribuir", "label": "Atribuir", "field_type": "header"},
        _list(DEPT, "Departamento", "automatic_sessions", automatic_source_field_key="custom_departamentos"),
        _list("custom_colaborador", "Colaborador", "department_members"),
        _list(ROLE, "Função", "department_roles"),
        _list(ROOM, "Sala", "manual", list_key="list_salas", manual_list_items=["Sala 1", "Sala 2"]),
        {"key": "custom_data", "label": "Data", "field_type": "date"},
    ],
    "process_lists": [{"key": "list_salas", "items": ["Sala 1", "Sala 2"]}, {"key": "list_outra", "items": ["x"]}],
    "single_slot_fields": [DEPT, ROLE, ROOM, "custom_data"],
    "subsequent_fields": [{
        "trigger_field": DEPT, "field_key": ROOM, "operator": "equals", "trigger_value": "Crianças",
        "target_type": "field", "effect": "show",
    }],
}
TEAM = {
    "additional_fields": [
        _list("custom_dias", "Dias", "manual", manual_list_items=["Domingo", "Quarta-feira"]),
        _list("custom_semana", "Semana", "manual", manual_list_items=["1.ª semana", "Última semana"]),
    ],
    "process_quantity_fields": [{"scale_fields": {"weekday": "custom_dias", "preferred_week": "custom_semana"}}],
}


def _roles(*names):
    return json.dumps({"quantity__sessoes__mult": json.dumps([{"campo": name} for name in names])})


@pytest.fixture()
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (Entity, EntityMenuData, SidebarMenuSetting, Department, ProcessRecord):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add(Entity(id=1, name="Entidade Teste"))
        session.add_all([
            Department(id=1, entity_id=1, name="Crianças", is_active=True, dynamic_values=_roles("Professor", "Monitor")),
            Department(id=2, entity_id=1, name="Diaconato", is_active=True, dynamic_values=_roles("Ceia", "Portaria")),
        ])
        for key, config in (("escala_x", SCALE), ("equipa_x", TEAM), ("sessoes", {"process_quantity_fields": [{
            "key": "mult", "mode": "multiply", "header_key": "custom_departamentos", "repeated_field_keys": ["campo"],
        }]})):
            session.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=key, menu_config=json.dumps(config)))
        session.commit()
        session.info["menus"] = script.create_menus(session, scale_key="escala_x", team_key="equipa_x", entity_id=1)
        session.commit()
        yield session


def _save(session, monkeypatch, menu_key, values, *, scope=None, record_id=""):
    config = session.info["menus"][menu_key]
    monkeypatch.setattr(
        process_data, "record_scope_for_menu_v1", lambda *a, **k: DEPARTMENT_RECORD_SCOPE_V1 if scope else "todos"
    )
    monkeypatch.setattr(process_data, "load_department_record_scope_v1", lambda *a, **k: scope)
    monkeypatch.setattr(process_data, "object_field_levels_v1", lambda *a, **k: None)
    response = process_data._save_entity_process_record(
        session=session,
        submitted_form=FormData([(f"process_field__{key}", value) for key, value in values.items()]),
        process_setting={
            "key": menu_key, "menu_config": config, "process_field_options": config["additional_fields"],
            "process_subsequent_fields": config["subsequent_fields"], "process_record_status_field_key": "__estado",
        },
        menu_key=menu_key, section_key="custom_registo",
        section_field_keys=[field["key"] for field in config["additional_fields"][1:]],
        history_action="update" if record_id else "create", record_id=record_id, entity_id=1, user_id=1,
    )
    return unquote_plus(response.headers["location"])


SLOT = {DEPT: "Diaconato", ROLE: "Ceia", DAY: "Domingo", WEEK: "1.ª semana", QUANTITY: "2"}
CONFLICT = {DEPT: "Diaconato", ROLE: "Ceia", REACH: script.SAME_DEPARTMENT, OTHER: "Portaria"}


@pytest.mark.parametrize("menu_key, tab, columns", [
    (SLOTS, "Lugares", ["Departamento", "Função", "Sala", "Dia da semana", "Semana do mês", "Quantidade de pessoas", "Estado"]),
    (CONFLICTS, "Conflitos de funções", ["Departamento", "Função", "Incompatível com", "Função incompatível", "Estado"]),
])
def test_menus_nascem_em_lista_partilhada_com_todas_as_colunas(db, menu_key, tab, columns):
    stored = json.loads(db.execute(
        select(SidebarMenuSetting.menu_config).where(SidebarMenuSetting.menu_key == menu_key)
    ).scalar_one())
    assert stored == db.info["menus"][menu_key]
    layout = resolve_dynamic_process_layout_config(
        menu_key, "", stored, visible_field_rows=stored["process_visible_field_rows"],
        field_options=stored["additional_fields"],
    )
    assert layout["is_list_process"] and layout["state_enabled"] and stored["shared_records"]
    assert [column["label"] for column in layout["list_columns"]] == columns
    assert stored["additional_fields"][0]["label"] == layout["plural_label"] == tab
    assert (stored["sidebar_section"], stored["visibility_scopes"]) == ("igreja", ["owner", "legado"])


def test_listas_e_regras_vem_da_escala_e_da_equipa(db):
    slots, conflicts = db.info["menus"][SLOTS], db.info["menus"][CONFLICTS]
    by_key = {field["key"]: field for field in slots["additional_fields"]}
    assert by_key[DAY]["manual_list_items"] == ["Domingo", "Quarta-feira"]
    assert by_key[WEEK]["manual_list_items"] == ["Todas", "1.ª semana", "Última semana"]
    assert [item["key"] for item in slots["process_lists"]] == [
        "list_salas", "list_dia_da_semana", "list_semana_do_mes", "list_quantidade",
    ]
    assert [(rule["field_key"], rule["trigger_value"]) for rule in slots["subsequent_fields"]] == [(ROOM, "Crianças")]
    assert [(rule["field_key"], rule["trigger_value"]) for rule in conflicts["subsequent_fields"]] == [
        (OTHER, script.SAME_DEPARTMENT)
    ]


def test_nao_cria_duas_vezes_e_exige_a_configuracao_da_equipa(db):
    with pytest.raises(SystemExit, match="Ja existe"):
        script.create_menus(db, scale_key="escala_x", team_key="equipa_x", entity_id=1)
    with pytest.raises(SystemExit, match="não tem o menu"):
        script.create_menus(db, scale_key="escala_x", team_key="nenhum", entity_id=1)
    with pytest.raises(SystemExit, match="configuração da escala"):
        script.slots_config(SCALE, {}, {"process_list_config": {}})


@pytest.mark.parametrize("change, error", [
    ({}, "mesmos dados"),
    ({QUANTITY: "3"}, "mesmos dados"),
    ({WEEK: "Todas"}, ""),
    ({DAY: "Quarta-feira"}, ""),
    ({ROLE: "Portaria"}, ""),
    ({ROLE: "Professor"}, "não existe no departamento"),
    ({QUANTITY: "", DAY: "Quarta-feira"}, "Preencha"),
])
def test_lugar_so_uma_quantidade_por_combinacao(db, monkeypatch, change, error):
    assert "profile_success" in _save(db, monkeypatch, SLOTS, SLOT)
    location = _save(db, monkeypatch, SLOTS, {**SLOT, **change})
    assert (error in location and "profile_error" in location) if error else "profile_success" in location


def test_sala_so_e_pedida_no_departamento_que_a_usa(db, monkeypatch):
    kids = {**SLOT, DEPT: "Crianças", ROLE: "Professor"}
    assert "Preencha" in _save(db, monkeypatch, SLOTS, kids)
    assert "profile_success" in _save(db, monkeypatch, SLOTS, {**kids, ROOM: "Sala 1"})
    assert "profile_success" in _save(db, monkeypatch, SLOTS, {**kids, ROOM: "Sala 2"})
    assert "mesmos dados" in _save(db, monkeypatch, SLOTS, {**kids, ROOM: "Sala 2"})


def test_incompatibilidade_valida_as_duas_funcoes(db, monkeypatch):
    assert "profile_success" in _save(db, monkeypatch, CONFLICTS, CONFLICT)
    assert "mesmos dados" in _save(db, monkeypatch, CONFLICTS, CONFLICT)
    assert "Função incompatível" in _save(db, monkeypatch, CONFLICTS, {**CONFLICT, OTHER: "Monitor"})
    assert "Preencha" in _save(db, monkeypatch, CONFLICTS, {**CONFLICT, OTHER: ""})
    others = {DEPT: "Diaconato", ROLE: "Ceia", REACH: script.OTHER_DEPARTMENTS}
    assert "profile_success" in _save(db, monkeypatch, CONFLICTS, others)
    assert len(list_process_records(db, entity_id=1, menu_key=CONFLICTS)) == 2


@pytest.mark.parametrize("menu_key, values", [(SLOTS, SLOT), (CONFLICTS, CONFLICT)])
def test_lider_so_configura_o_seu_departamento(db, monkeypatch, menu_key, values):
    own, other = (DepartmentRecordScope(frozenset({name}), frozenset({DEPT}), 1) for name in ("diaconato", "crianças"))
    assert "profile_error" in _save(db, monkeypatch, menu_key, values, scope=other)
    assert list_process_records(db, entity_id=1, menu_key=menu_key) == []
    assert "profile_success" in _save(db, monkeypatch, menu_key, values, scope=own)
