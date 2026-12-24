"""Lugares da escala e opção de acumular funções: criados por configuração, com as regras no servidor."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from urllib.parse import unquote_plus

import pytest
from jinja2 import Environment, FileSystemLoader
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.datastructures import FormData

from appgenesis.admin_subprocesses.multiply_fields import read_multiply_rows_v1
from appgenesis.admin_subprocesses.registry import DEPARTAMENTOS_ADMIN_CONFIG
from appgenesis.admin_subprocesses.service import build_admin_subprocess_state
from appgenesis.dynamic_process_layout import resolve_dynamic_process_layout_config
from appgenesis.models import Entity, EntityMenuData, SidebarMenuSetting
from appgenesis.models.department import Department
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.services.department_memberships import list_department_role_values, list_department_roles
from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1, DepartmentRecordScope
from appgenesis.services.process_records_service import list_process_records

# scripts/ nao esta no caminho do pytest: carrega-se pelo ficheiro.
_spec = importlib.util.spec_from_file_location(
    "menu_lugares_escala_v1", Path(__file__).resolve().parents[1] / "scripts" / "menu_lugares_escala_v1.py"
)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

SLOTS = "lugares_da_escala"
DEPT, ROLE, ROOM = "custom_departamento", "custom_funcao", "custom_sala"
DAY, WEEK, QUANTITY = "custom_dia_da_semana", "custom_semana_do_mes", "custom_quantidade"
SHARE = "custom_acumular_no_mesmo_dia"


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


DEPARTMENTS = {
    "additional_fields": [{"key": "custom_departamentos", "label": "Departamentos", "field_type": "header"},
                          {"key": "campo", "label": "Cargo", "field_type": "text", "occupation": "multiply"}],
    "process_visible_fields": ["custom_departamentos", "campo"],
    "process_visible_field_rows": [{"field_key": "campo", "header_key": "custom_departamentos", "display_order": 25}],
    "process_quantity_fields": [{
        "key": "mult", "label": "Cargo", "mode": "multiply", "header_key": "custom_departamentos",
        "repeated_field_keys": ["campo"], "max_items": 10, "unique_fields": ["campo"],
    }],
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
        for key, config in (("escala_x", SCALE), ("equipa_x", TEAM), ("sessoes", DEPARTMENTS)):
            session.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=key, menu_config=json.dumps(config)))
        session.commit()
        session.info["menus"] = script.create_menus(session, scale_key="escala_x", team_key="equipa_x", entity_id=1)
        session.commit()
        yield session


def _save(session, monkeypatch, menu_key, values, *, scope=None, record_id=""):
    config = session.info["menus"][menu_key]
    monkeypatch.setattr(
        process_record_save, "record_scope_for_menu_v1", lambda *a, **k: DEPARTMENT_RECORD_SCOPE_V1 if scope else "todos"
    )
    monkeypatch.setattr(process_record_save, "load_department_record_scope_v1", lambda *a, **k: scope)
    monkeypatch.setattr(process_record_save, "object_field_levels_v1", lambda *a, **k: None)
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


def test_menu_nasce_em_lista_partilhada_com_todas_as_colunas(db):
    menu_key = SLOTS
    stored = json.loads(db.execute(
        select(SidebarMenuSetting.menu_config).where(SidebarMenuSetting.menu_key == menu_key)
    ).scalar_one())
    assert stored == db.info["menus"][menu_key]
    layout = resolve_dynamic_process_layout_config(
        menu_key, "", stored, visible_field_rows=stored["process_visible_field_rows"],
        field_options=stored["additional_fields"],
    )
    assert layout["is_list_process"] and layout["state_enabled"] and stored["shared_records"]
    assert [column["label"] for column in layout["list_columns"]] == [
        "Departamento", "Função", "Sala", "Dia da semana", "Semana do mês", "Quantidade de pessoas", "Estado",
    ]
    assert stored["additional_fields"][0]["label"] == layout["plural_label"] == "Lugares"
    assert (stored["sidebar_section"], stored["visibility_scopes"]) == ("igreja", ["owner", "legado"])


def test_listas_e_regras_vem_da_escala_e_da_equipa(db):
    slots = db.info["menus"][SLOTS]
    by_key = {field["key"]: field for field in slots["additional_fields"]}
    assert by_key[DAY]["manual_list_items"] == ["Domingo", "Quarta-feira"]
    assert by_key[WEEK]["manual_list_items"] == ["Todas", "1.ª semana", "Última semana"]
    assert [item["key"] for item in slots["process_lists"]] == [
        "list_salas", "list_dia_da_semana", "list_semana_do_mes", "list_quantidade",
    ]
    assert [(rule["field_key"], rule["trigger_value"]) for rule in slots["subsequent_fields"]] == [(ROOM, "Crianças")]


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


def test_acumular_e_mais_um_campo_na_linha_de_cada_funcao(db):
    before = list_department_roles(db, entity_id=1)
    config = script.create_sharing_field(db, entity_id=1)
    assert list_department_roles(db, entity_id=1) == before
    assert list_department_role_values(db, entity_id=1, value_key=SHARE) == {
        ("Crianças", "Professor"): "", ("Crianças", "Monitor"): "", ("Diaconato", "Ceia"): "", ("Diaconato", "Portaria"): "",
    }
    changed = {key for key in {*DEPARTMENTS, *config} if DEPARTMENTS.get(key) != config.get(key)}
    assert changed == {
        "additional_fields", "process_lists", "process_quantity_fields", "process_visible_fields", "visible_fields",
        "process_visible_field_rows", "process_visible_field_header_map", "visible_field_headers",
    }
    with pytest.raises(SystemExit, match="mais do que um campo"):
        script.create_sharing_field(db, entity_id=1)


def test_ecra_departamentos_mostra_e_grava_a_opcao(db):
    config = script.create_sharing_field(db, entity_id=1)
    setting = {"key": "sessoes", "process_field_options": config["additional_fields"][1:], **config}
    rows = [{"campo": "Ceia", SHARE: "Pode acumular"}, {"campo": "Portaria"}]
    row = {"key": "2", "label": "Diaconato", "values": {"quantity__sessoes__mult": json.dumps(rows)}}
    state = build_admin_subprocess_state(
        config=DEPARTAMENTOS_ADMIN_CONFIG, rows=[row], edit_key="2", menu_key="sessoes", sidebar_menu_settings=[setting],
    )
    block = next(field for field in state.resolved_dynamic_fields if field["field_type"] == "multiply")
    assert block["rows"] == rows
    macro = Environment(loader=FileSystemLoader("templates")).get_template("macros/admin_subprocess.html").module
    html = str(macro.render_admin_subprocess_dynamic_field(block))
    assert '<option value="">Acumula no mesmo dia?</option>' in html
    assert [f'value="{option}"' in html for option in script.SHARING_OPTIONS] == [True] * 3
    form = FormData([(field["input_name"], value) for values in (("Ceia", "Pode acumular"), ("Portaria", ""))
                     for field, value in zip(block["fields"], values)])
    saved, error = read_multiply_rows_v1(form, [block])
    assert error == "" and json.loads(saved["quantity__sessoes__mult"]) == rows


def test_lider_so_configura_o_seu_departamento(db, monkeypatch):
    menu_key, values = SLOTS, SLOT
    own, other = (DepartmentRecordScope(frozenset({name}), frozenset({DEPT}), 1) for name in ("diaconato", "crianças"))
    assert "profile_error" in _save(db, monkeypatch, menu_key, values, scope=other)
    assert list_process_records(db, entity_id=1, menu_key=menu_key) == []
    assert "profile_success" in _save(db, monkeypatch, menu_key, values, scope=own)
