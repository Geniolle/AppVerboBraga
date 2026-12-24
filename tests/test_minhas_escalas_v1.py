"""Minhas Escalas: cada pessoa vê só o que lhe está atribuído, de hoje em diante, e só responde à presença."""

from __future__ import annotations

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.datastructures import FormData

from appgenesis.dynamic_process_layout import resolve_dynamic_process_layout_config
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import Entity, EntityMenuData, SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember, EntitySequence
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.services import own_records_view as view
from appgenesis.services.process_records_service import create_process_record, get_process_record, list_process_records

# scripts/ nao esta no caminho do pytest: carrega-se pelo ficheiro.
_spec = importlib.util.spec_from_file_location(
    "menu_lugares_escala_v1", Path(__file__).resolve().parents[1] / "scripts" / "menu_lugares_escala_v1.py"
)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

MENU, SCALE_MENU, HEADER = "minhas_escalas", "escala_x", "custom_atribuir"
DEPT, PERSON, ROLE, ROOM, DAY = (
    "custom_departamento", "custom_colaborador", "custom_funcao", "custom_sala", "custom_data",
)
ANSWER, ORIGIN = "custom_presenca", "auto_scale__origin"
ANA, BRUNO, NOBODY = 101, 102, 999
OWNER, OTHER = 2, 3
TODAY = date.today()
FIELDS = [
    {"key": HEADER, "label": "Atribuir", "field_type": "header"},
    {"key": DEPT, "label": "Departamento", "field_type": "list", "list_source_type": "automatic_sessions",
     "automatic_source_field_key": "custom_departamentos"},
    {"key": PERSON, "label": "Colaborador", "field_type": "list", "list_source_type": "department_members"},
    {"key": ROLE, "label": "Função", "field_type": "list", "list_source_type": "department_roles"},
    {"key": ROOM, "label": "Sala", "field_type": "list", "list_source_type": "manual", "manual_list_items": ["Sala 1"]},
    {"key": "custom_periodo", "label": "Período", "field_type": "text"},
    {"key": DAY, "label": "Data", "field_type": "date"},
]
SCALE = {
    "shared_records": True, "sidebar_section": "igreja", "additional_fields": FIELDS,
    "visible_field_headers": {field["key"]: HEADER for field in FIELDS[1:]},
    "single_slot_fields": [DEPT, ROLE, ROOM, DAY],
}


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (Entity, EntityMenuData, SidebarMenuSetting, User, Department, EntityMember,
                  EntityDepartmentMembership, EntitySequence, ProcessRecord):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add_all([
            Entity(id=1, name="Entidade Teste", profile_scope="legado", is_active=True),
            Entity(id=OWNER, name="Entidade Owner", profile_scope="owner", is_active=True),
            Entity(id=OTHER, name="Outra Entidade", profile_scope="legado", is_active=True),
        ])
        session.add_all([Department(id=1, entity_id=1, name="Crianças", is_active=True),
                         Department(id=2, entity_id=1, name="Louvor", is_active=True)])
        session.add(SidebarMenuSetting(
            entity_id=1, menu_key=SCALE_MENU, menu_label="Escala", menu_config=json.dumps(SCALE)
        ))
        _person(session, 1, "Ana Exemplo", 1)
        _person(session, 2, "Bruno Exemplo", 2)
        session.commit()
        session.info["menus"] = script.create_own_scales_menu(session, scale_key=SCALE_MENU, entity_id=1)
        session.commit()
        yield session


def _person(session, key, name, department):
    session.add(EntityMember(entity_id=1, id=key, full_name=name, primary_phone=f"91{key}", legacy_member_id=key))
    session.add(User(id=100 + key, member_id=key, login_email=f"u{key}@x.pt", password_hash="x"))
    session.add(EntityDepartmentMembership(
        entity_id=1, id=key, entity_member_id=key, department_id=department, role_name="Colaborador", is_active=True,
    ))
    session.flush()


def _add(db, person, days, *, department="Crianças", menu=SCALE_MENU, entity_id=1, **extra):
    state = extra.pop("state", "ativo")
    record_id = create_process_record(db, entity_id=entity_id, menu_key=menu, state=state, created_by_user_id=1, values={
        DEPT: department, PERSON: person, ROLE: "Monitor", DAY: (TODAY + timedelta(days)).isoformat(),
        "custom_periodo": "janeiro", ORIGIN: '{"run": "r"}', **extra,
    })
    db.commit()
    return record_id


def _mine(db, user_id):
    return view.list_own_records(db, entity_id=1, menu_config=db.info["menus"][MENU], viewer_user_id=user_id)


def _ids(db, user_id):
    return [record["record_id"] for record in _mine(db, user_id)]


def _stored(db, record_id):
    db.expire_all()
    return get_process_record(db, entity_id=1, menu_key=SCALE_MENU, record_id=record_id)["values"]


def _post(db, monkeypatch, menu, record_id, values, *, user_id=ANA, action="update", levels=None):
    config = db.info["menus"][menu]
    for name in ("people_outside_department_v1", "roles_outside_department_v1", "roles_not_assigned_to_person_v1"):
        monkeypatch.setattr(process_record_save, name, lambda *a, **k: [])
    monkeypatch.setattr(process_record_save, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(process_record_save, "object_field_levels_v1", lambda *a, **k: levels)
    response = process_data._save_entity_process_record(
        session=db, submitted_form=FormData([(f"process_field__{key}", value) for key, value in values.items()]),
        process_setting={
            "key": menu, "menu_config": config, "process_field_options": config["additional_fields"],
            "process_subsequent_fields": config.get("subsequent_fields"), "process_record_status_field_key": "__estado",
        },
        menu_key=menu, section_key=config["additional_fields"][0]["key"],
        section_field_keys=[field["key"] for field in config["additional_fields"][1:]],
        history_action=action, record_id=record_id, entity_id=1, user_id=user_id,
    )
    return unquote_plus(response.headers["location"])


# ###################################################################################
# (1) O QUE APARECE
# ###################################################################################
def test_so_os_meus_de_hoje_em_diante_por_data(db):
    later, today = _add(db, "Ana Exemplo", 14), _add(db, " ana  exemplo ", 0)
    _add(db, "Ana Exemplo", -1)
    _add(db, "Ana Exemplo", 7, state="inativo")
    _add(db, "Ana Exemplo", 7, menu="rascunho_x")
    _add(db, "Ana Exemplo", 7, entity_id=2)
    other = _add(db, "Bruno Exemplo", 7)
    assert _ids(db, ANA) == [today, later]
    assert _ids(db, BRUNO) == [other]
    assert _ids(db, NOBODY) == [] and _ids(db, None) == []


def test_nome_com_acentos_em_todas_as_palavras(db):
    _person(db, 4, "Íris Conceição", 1)
    record_id = _add(db, "Íris Conceição", 1)
    assert _ids(db, 104) == [record_id]


def test_so_saem_os_campos_da_vista(db):
    _add(db, "Ana Exemplo", 1, **{ROOM: "Sala 1"})
    record = _mine(db, ANA)[0]
    assert set(record["values"]) == {DEPT, ROLE, ROOM, DAY}
    assert (record["section_key"], record["created_by_user_id"]) == ("custom_registo", ANA)


def test_nomes_iguais_so_contam_nos_meus_departamentos(db):
    _person(db, 3, "Ana Exemplo", 2)
    kids, worship = _add(db, "Ana Exemplo", 1), _add(db, "Ana Exemplo", 2, department="Louvor")
    assert _ids(db, ANA) == [kids]
    assert _ids(db, 103) == [worship]


# ###################################################################################
# (2) RESPONDER
# ###################################################################################
def test_responder_grava_so_a_presenca_na_escala(db, monkeypatch):
    record_id = _add(db, "Ana Exemplo", 1)
    before = _stored(db, record_id)
    location = _post(db, monkeypatch, MENU, record_id, {ANSWER: "Não posso", ROLE: "Outra", PERSON: "Bruno Exemplo"})
    assert "profile_success" in location
    assert _stored(db, record_id) == {**before, ANSWER: "Não posso"}
    assert _mine(db, ANA)[0]["values"][ANSWER] == "Não posso"
    assert "profile_success" in _post(db, monkeypatch, MENU, record_id, {ANSWER: "Confirmada"})
    assert _stored(db, record_id)[ANSWER] == "Confirmada"


@pytest.mark.parametrize("person, days, change", [
    ("Bruno Exemplo", 1, {}), ("Ana Exemplo", -1, {}),
    ("Ana Exemplo", 1, {"values": {ANSWER: "Talvez"}}), ("Ana Exemplo", 1, {"values": {}}),
    ("Ana Exemplo", 1, {"action": "delete"}), ("Ana Exemplo", 1, {"action": "toggle_status"}),
    ("Ana Exemplo", 1, {"action": "create"}), ("Ana Exemplo", 1, {"levels": {ANSWER: False}}),
])
def test_o_servidor_recusa_tudo_o_resto(db, monkeypatch, person, days, change):
    record_id = _add(db, person, days)
    before = _stored(db, record_id)
    values = change.pop("values", {ANSWER: "Confirmada"}) if change else {ANSWER: "Confirmada"}
    assert "profile_error" in _post(db, monkeypatch, MENU, record_id, values, **change)
    assert _stored(db, record_id) == before
    assert len(list_process_records(db, entity_id=1, menu_key=SCALE_MENU)) == 1


# ###################################################################################
# (3) MENU DE ORIGEM
# ###################################################################################
@pytest.mark.parametrize("change, kept", [
    ({}, True), ({ROLE: "Professor"}, True), ({ANSWER: "Não posso"}, True), ({ANSWER: ""}, True),
    ({PERSON: "Bruno Exemplo"}, False), ({DAY: (TODAY + timedelta(8)).isoformat()}, False),
])
def test_lider_nao_muda_a_resposta_e_trocar_a_pessoa_ou_a_data_limpa_a(db, monkeypatch, change, kept):
    record_id = _add(db, "Ana Exemplo", 1, **{ANSWER: "Confirmada"})
    stored = _stored(db, record_id)
    assert "profile_success" in _post(db, monkeypatch, SCALE_MENU, record_id, {**stored, **change})
    assert _stored(db, record_id).get(ANSWER) == ("Confirmada" if kept else None)
    assert _stored(db, record_id)[ORIGIN] == stored[ORIGIN]


def test_registo_novo_ou_copiado_nasce_sem_resposta(db, monkeypatch):
    values = {DEPT: "Louvor", PERSON: "Ana Exemplo", ROLE: "Baixo", DAY: TODAY.isoformat(), ANSWER: "Confirmada"}
    assert "profile_success" in _post(db, monkeypatch, SCALE_MENU, "", values, action="create")
    assert ANSWER not in list_process_records(db, entity_id=1, menu_key=SCALE_MENU)[0]["values"]


# ###################################################################################
# (4) CONFIGURAÇÃO E ECRÃ
# ###################################################################################
def test_menu_nasce_em_lista_com_uma_aba(db):
    config = db.info["menus"][MENU]
    layout = resolve_dynamic_process_layout_config(
        MENU, "", config, visible_field_rows=config["process_visible_field_rows"],
        field_options=config["additional_fields"],
    )
    assert layout["is_list_process"] and config["shared_records"] and not layout["state_enabled"]
    assert [column["label"] for column in layout["list_columns"]] == [
        "Data", "Departamento", "Função", "Sala", "Presença",
    ]
    assert config["additional_fields"][0]["label"] == "Atribuídos a mim"
    # Nenhuma lista de pessoas ou de cargos vai para o browser de quem só vê as suas escalas.
    assert {f.get("list_source_type") for f in config["additional_fields"]} == {None, "manual"}


@pytest.mark.parametrize("entity_id", [1, OWNER, OTHER])
def test_menu_e_do_owner_em_geral_e_aparece_em_todas_as_entidades(db, entity_id):
    menus = {row["key"]: row for row in get_sidebar_menu_settings(db, active_entity_id=entity_id)}
    assert (menus[MENU]["owner_entity_id"], menus[MENU]["sidebar_section_key"]) == (OWNER, "geral")
    assert (SCALE_MENU in menus) == (entity_id == 1)


def test_menu_nao_se_cria_duas_vezes(db):
    with pytest.raises(SystemExit, match="já existe"):
        script.create_own_scales_menu(db, scale_key=SCALE_MENU, entity_id=1)


def test_escala_so_ganha_o_campo_presenca(db):
    scale = db.info["menus"][SCALE_MENU]
    assert scale["additional_fields"][:-1] == FIELDS
    assert (scale["additional_fields"][-1]["key"], scale["additional_fields"][-1]["is_required"]) == (ANSWER, False)
    assert {key for key in {*SCALE, *scale} if SCALE.get(key) != scale.get(key)} == {
        "additional_fields", "answer_field", "process_lists", "visible_fields", "process_visible_fields",
        "visible_field_headers", "process_visible_field_header_map", "process_visible_field_rows",
    }
    with pytest.raises(SystemExit, match="Presença"):
        script.own_scales_config(scale, {"process_list_config": {}}, SCALE_MENU)


def _readonly(db, menu, config=None):
    fields = db.info["menus"][menu]["additional_fields"]
    setting = {"key": menu, "menu_config": config if config is not None else db.info["menus"][menu],
               "process_additional_fields": fields, "process_field_options": fields}
    view.mark_answer_fields(setting)
    return setting, {f["key"] for f in setting["process_field_options"] if f.get("object_readonly")}


def test_so_a_presenca_se_altera_na_vista_e_so_ela_se_tranca_na_escala(db):
    setting, locked = _readonly(db, MENU)
    assert locked == {DAY, DEPT, ROLE, ROOM} and setting["own_records_view"] and setting["hide_inactive_records"]
    setting, locked = _readonly(db, SCALE_MENU)
    assert locked == {ANSWER} and "own_records_view" not in setting
    setting, locked = _readonly(db, SCALE_MENU, {})
    assert locked == set() and "hide_inactive_records" not in setting


def test_ecra_usa_um_so_cartao_sem_criar():
    lists, card = (Path("static/js/new_user", name).read_text(encoding="utf-8")
                   for name in ("04_dynamic_process_lists.js", "06_dynamic_process_card.js"))
    assert "function applyOwnRecordsLayoutV1(" in lists and "activeTitle: label }" in lists
    assert "processSetting.own_records_view" in card and "onCreate: layoutConfig.noCreate" in card