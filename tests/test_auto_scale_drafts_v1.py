"""Rascunho da escala: guardar um pedido calcula-o, o líder ajusta-o, publica-o na Escala e pode anular."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.datastructures import FormData

from appgenesis.dynamic_process_layout import resolve_dynamic_process_layout_config
from appgenesis.models import Entity, EntityMenuData, SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.services.auto_scale import drafts, publish
from appgenesis.services.auto_scale.loader import ORIGIN_KEY, load_scale_input
from appgenesis.services.auto_scale.engine import Need, Person, Published, ScaleInput, generate
from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1, DepartmentRecordScope
from appgenesis.services.process_records_service import list_process_records


def _script(name):
    # scripts/ nao esta no caminho do pytest: carrega-se pelo ficheiro.
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


menus_script, link_script = _script("menu_lugares_escala_v1"), _script("escala_automatica_v1")
RUNS, ITEMS, SCALE_MENU = "gerar_escala", "rascunho_da_escala", "escala_x"
DEPT, WHO, ROLE, ROOM, DAY = "c_dep", "c_pessoa", "c_funcao", "c_sala", "c_data"
START, CLOSED, SUMMARY = "custom_a_partir_de", "custom_datas_sem_culto", "custom_resumo"
PERIOD, ACTION, STATUS = "c_periodo", "custom_ao_guardar", "custom_situacao"
PUBLISH, UNDO = "Publicar na Escala", "Anular a publicação"
LOCK, REASON, OTHERS, OUT = "custom_fixar", "custom_motivo", "custom_outros_candidatos", "custom_quem_ficou_de_fora"
MENUS = {"slots": "lugares_da_escala", "absences": "ausencias_x"}


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _list(key, source, **extra):
    return {"key": key, "label": key, "field_type": "list", "list_source_type": source, **extra}


SCALE = {
    "additional_fields": [
        _list(DEPT, "automatic_sessions", automatic_source_field_key="custom_departamentos"),
        _list(WHO, "department_members"), _list(ROLE, "department_roles"),
        _list(ROOM, "manual", manual_list_items=["Sala 1", "Sala 2"]),
        {"key": PERIOD, "label": "Período", "field_type": "text", "is_required": True},
        {"key": DAY, "label": "Data", "field_type": "date"},
    ],
    "subsequent_fields": [],
    "unique_fields": [DEPT, WHO, ROLE, ROOM, DAY],
    "single_slot_fields": [DEPT, ROLE, ROOM, DAY],
}
TEAM = {
    "additional_fields": [
        _list("t_vezes", "manual", manual_list_items=["1 vez ao mês", "2 vezes ao mês"]),
        _list("t_dep", "automatic_sessions"), _list("t_cargo", "manual"), _list("t_funcao", "department_roles"),
        _list("t_dia", "manual", manual_list_items=["Domingo", "Quarta-feira"]),
        _list("t_semana", "manual", manual_list_items=["1.ª semana", "Última semana"]),
        {"key": "t_prio", "field_type": "number"},
    ],
    "process_quantity_fields": [{
        "key": "grupo", "repeated_field_keys": ["t_dep", "t_cargo", "t_vezes", "t_funcao", "t_dia", "t_semana", "t_prio"],
        "scale_fields": {"weekday": "t_dia", "preferred_week": "t_semana", "priority": "t_prio"},
    }],
}
ABSENCES = {"additional_fields": [{"key": "a_de", "field_type": "date"}, {"key": "a_ate", "field_type": "date"}]}
DEPARTMENTS = {
    "additional_fields": [{"key": "d_funcao", "label": "Função", "field_type": "text"}],
    "process_quantity_fields": [{"key": "mult", "mode": "multiply", "header_key": "custom_departamentos",
                                 "repeated_field_keys": ["d_funcao"]}],
}


@pytest.fixture()
def db(monkeypatch):
    monkeypatch.setattr(drafts, "_today", lambda: date(2027, 1, 1))
    monkeypatch.setattr(process_record_save, "object_field_levels_v1", lambda *a, **k: None)
    monkeypatch.setattr(publish, "object_field_levels_v1", lambda *a, **k: None)
    monkeypatch.setattr(publish, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(publish, "can_act_on_menu_v1", lambda *a, **k: True)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (Entity, EntityMenuData, SidebarMenuSetting, Department, ProcessRecord, User, EntityMember,
                  EntityDepartmentMembership):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add(Entity(id=1, name="Entidade Teste"))
        session.add_all([Department(id=1, entity_id=1, name="Dep Um", is_active=True),
                         Department(id=2, entity_id=1, name="Dep Dois", is_active=True)])
        for key, config in ((SCALE_MENU, SCALE), ("equipa_x", TEAM), ("ausencias_x", ABSENCES), ("sessoes", DEPARTMENTS)):
            session.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=key, menu_config=json.dumps(config)))
        session.commit()
        menus_script.create_menus(session, scale_key=SCALE_MENU, team_key="equipa_x", entity_id=1)
        menus_script.create_sharing_field(session, entity_id=1)
        _link(session)
        menus_script.create_draft_menus(session, scale_key=SCALE_MENU, entity_id=1)
        for number, name in enumerate(("Ana", "Bia", "Caio", "Duda"), start=1):
            _person(session, number, name, priority=number)
        _person(session, 5, "Eva", positions=["Beta"])
        _person(session, 6, "Fred", department=2)
        for department in ("Dep Um", "Dep Dois"):
            _slot(session, department)
        session.commit()
        yield session


def _link(session):
    return link_script.configure(session, scale_key=SCALE_MENU, team_key="equipa_x", menus=MENUS, entity_id=1)


def _person(session, number, name, *, department=1, priority=None, positions=("Alfa",)):
    session.add(EntityMember(entity_id=1, id=number, full_name=name, legacy_member_id=number * 10))
    session.add(EntityDepartmentMembership(
        entity_id=1, id=number * 100, entity_member_id=number, department_id=department, role_name="Colaborador",
        is_active=True, positions=list(positions), availability="1 vez ao mês", scale_settings={"priority": priority},
    ))


def _record(session, menu, values):
    number = len(session.scalars(select(ProcessRecord.id)).all())
    session.add(ProcessRecord(entity_id=1, menu_key=menu, record_id=f"r{number}", state="ativo", section_key="",
                              values_json=json.dumps(values)))
    session.flush()


def _slot(session, department):
    _record(session, MENUS["slots"], {DEPT: department, ROLE: "Alfa", "custom_dia_da_semana": "Domingo",
                                      "custom_semana_do_mes": "Todas", "custom_quantidade": "1"})


def _config(session, menu_key):
    return json.loads(session.scalar(
        select(SidebarMenuSetting.menu_config).where(SidebarMenuSetting.menu_key == menu_key)
    ))


def _save(session, monkeypatch, menu_key, values, *, record_id="", action="", state="", scope=None):
    config = _config(session, menu_key)
    monkeypatch.setattr(
        process_record_save, "record_scope_for_menu_v1", lambda *a, **k: DEPARTMENT_RECORD_SCOPE_V1 if scope else "todos"
    )
    monkeypatch.setattr(process_record_save, "load_department_record_scope_v1", lambda *a, **k: scope)
    form = [(f"process_field__{key}", value) for key, value in values.items()]
    response = process_data._save_entity_process_record(
        session=session,
        submitted_form=FormData([*form, ("history_record_state", state)]),
        process_setting={
            "key": menu_key, "menu_config": config, "process_field_options": config["additional_fields"],
            "process_subsequent_fields": config["subsequent_fields"], "process_record_status_field_key": "__estado",
        },
        menu_key=menu_key, section_key="custom_registo",
        section_field_keys=[field["key"] for field in config["additional_fields"][1:]],
        history_action=action or ("update" if record_id else "create"), record_id=record_id, entity_id=1, user_id=1,
    )
    return unquote_plus(response.headers["location"])


RUN = {DEPT: "Dep Um", START: "2027-01-01"}


def _generate(session, monkeypatch, **change):
    location = _save(session, monkeypatch, RUNS, {**RUN, **change})
    assert "profile_success" in location, location
    return list_process_records(session, entity_id=1, menu_key=RUNS)[0]


def _items(session, state="ativo"):
    return list_process_records(session, entity_id=1, menu_key=ITEMS, state=state)


def _change(session, monkeypatch, item, **change):
    return _save(session, monkeypatch, ITEMS, {**item["values"], **change}, record_id=item["record_id"])


def _who(session):
    return {item["values"][DAY]: item["values"].get(WHO, "") for item in _items(session)}


def test_menus_nascem_em_lista_com_as_colunas_escolhidas(db):
    for menu_key, columns in ((RUNS, [DEPT, "A partir de", "Situação", "Datas sem culto (dia/mês/ano)"]),
                              (ITEMS, ["Data", ROLE, ROOM, WHO, "Fixar", DEPT])):
        stored = _config(db, menu_key)
        layout = resolve_dynamic_process_layout_config(
            menu_key, "", stored, visible_field_rows=stored["process_visible_field_rows"],
            field_options=stored["additional_fields"],
        )
        assert layout["is_list_process"] and layout["state_enabled"] and stored["shared_records"]
        # O Estado junta-se no ecrã; os textos longos não são colunas.
        assert [column["label"] for column in layout["list_columns"]] == columns and not layout["include_remaining_fields"]


def test_textos_do_servidor_escondem_se_enquanto_estao_vazios(db):
    for menu_key, keys in ((RUNS, {SUMMARY, STATUS}), (ITEMS, {REASON, OTHERS, OUT})):
        rules = {field["key"]: field.get("visible_when") for field in _config(db, menu_key)["additional_fields"]}
        assert {key for key, rule in rules.items() if rule} == keys
        assert all(rules[key]["trigger_field"] == key and rules[key]["operator"] == "is_not_empty" for key in keys)


def test_configurar_outra_vez_nao_desliga_o_rascunho(db):
    before = _config(db, SCALE_MENU)["auto_scale"]["drafts"]
    assert (before["runs"]["menu"], before["items"]["menu"]) == (RUNS, ITEMS)
    _link(db)
    assert _config(db, SCALE_MENU)["auto_scale"]["drafts"] == before


def test_sem_a_escala_ligada_nao_cria_os_menus(db):
    row = db.scalar(select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == SCALE_MENU))
    row.menu_config = json.dumps(SCALE)
    db.flush()
    with pytest.raises(SystemExit, match="ligue primeiro"):
        menus_script.create_draft_menus(db, scale_key=SCALE_MENU, entity_id=1)


def test_gerar_cria_o_rascunho_por_datas_com_motivos_e_nao_toca_na_escala(db, monkeypatch):
    run = _generate(db, monkeypatch)
    items = _items(db)
    assert [(item["values"][DAY], item["values"].get(WHO)) for item in items] == [
        ("2027-01-03", "Ana"), ("2027-01-10", "Bia"), ("2027-01-17", "Caio"), ("2027-01-24", "Duda"), ("2027-01-31", None),
    ]
    first, last = items[0]["values"], items[-1]["values"]
    assert first[REASON] == "É a sua vez na fila." and first[OTHERS] == "Bia\nCaio\nDuda"
    assert last[REASON] == "Ninguém pode servir nesta data." and "Ana: " in last[OUT]
    assert run["values"][SUMMARY].startswith("De 03/01/2027 a 31/01/2027: 5 lugares, 1 por preencher.")
    assert "Alfa: há mais lugares do que as pessoas cobrem." in run["values"][SUMMARY]
    assert list_process_records(db, entity_id=1, menu_key=SCALE_MENU) == []


def test_datas_sem_culto_saem_e_mal_escritas_param_sem_gravar(db, monkeypatch):
    location = _save(db, monkeypatch, RUNS, {**RUN, CLOSED: "10-01-2027"})
    assert "profile_error" in location and "10-01-2027" in location
    assert list_process_records(db, entity_id=1, menu_key=RUNS) == [] == _items(db)
    _generate(db, monkeypatch, **{CLOSED: "10/01/2027, 31/01/2027"})
    assert list(_who(db))[:2] == ["2027-01-03", "2027-01-17"] and "2027-01-31" not in _who(db)


def test_departamento_sem_lugares_para_e_nao_grava(db, monkeypatch):
    for row in db.scalars(select(ProcessRecord).where(ProcessRecord.menu_key == MENUS["slots"])):
        row.state = "inativo"
    db.commit()
    assert "ainda não tem lugares" in _save(db, monkeypatch, RUNS, RUN)
    assert list_process_records(db, entity_id=1, menu_key=RUNS) == []


def test_so_uma_geracao_ativa_por_departamento(db, monkeypatch):
    _generate(db, monkeypatch)
    assert "mesmos dados" in _save(db, monkeypatch, RUNS, RUN)


def test_trocar_a_pessoa_explica_e_avisa(db, monkeypatch):
    _generate(db, monkeypatch)
    second = _items(db)[1]
    assert "profile_success" in _change(db, monkeypatch, second, **{WHO: "Ana"})
    changed = _items(db)[1]["values"]
    assert changed[WHO] == "Ana"
    assert changed[REASON] == "Escolhido à mão. Atenção: Já serve na data anterior ou na seguinte."
    _change(db, monkeypatch, _items(db)[1], **{WHO: "Bia"})
    assert _items(db)[1]["values"][REASON] == "É a sua vez na fila."
    _change(db, monkeypatch, _items(db)[1], **{WHO: ""})
    assert _items(db)[1]["values"][REASON] == "Deixado vazio à mão."


def test_so_mudam_a_pessoa_e_fixar(db, monkeypatch):
    _generate(db, monkeypatch)
    before = _items(db)[0]
    location = _change(db, monkeypatch, before, **{
        DAY: "2027-02-07", ROLE: "Beta", DEPT: "Dep Dois", REASON: "x", OTHERS: "y", OUT: "z", LOCK: "1",
    })
    assert "profile_success" in location
    assert _items(db)[0]["values"] == {**before["values"], LOCK: "1"}


def test_recusa_quem_nao_tem_a_funcao_ou_nao_e_do_departamento(db, monkeypatch):
    _generate(db, monkeypatch)
    first = _items(db)[0]
    assert "não tem a função" in _change(db, monkeypatch, first, **{WHO: "Eva"})
    assert "não serve no departamento" in _change(db, monkeypatch, first, **{WHO: "Fred"})
    assert _items(db)[0]["values"] == first["values"]


def test_recusa_a_mesma_pessoa_duas_vezes_no_mesmo_lugar(db, monkeypatch):
    for row in db.scalars(select(ProcessRecord).where(ProcessRecord.menu_key == MENUS["slots"])):
        row.values_json = json.dumps({**json.loads(row.values_json), "custom_quantidade": "2"})
    db.commit()
    _generate(db, monkeypatch)
    first, second = _items(db)[:2]
    assert first["values"][DAY] == second["values"][DAY] and first["values"][WHO] != second["values"][WHO]
    assert "já está nesta função e data" in _change(db, monkeypatch, second, **{WHO: first["values"][WHO]})


def _two_rooms(session, monkeypatch):
    for row in session.scalars(select(ProcessRecord).where(ProcessRecord.menu_key == MENUS["slots"])):
        row.values_json = json.dumps({**json.loads(row.values_json), ROOM: "Sala 1"})
    _record(session, MENUS["slots"], {DEPT: "Dep Um", ROLE: "Alfa", ROOM: "Sala 2", "custom_dia_da_semana": "Domingo",
                                      "custom_semana_do_mes": "Todas", "custom_quantidade": "1"})
    session.commit()
    _generate(session, monkeypatch)
    first, second = _items(session)[:2]
    assert (first["values"][ROOM], second["values"][ROOM]) == ("Sala 1", "Sala 2")
    assert first["values"][DAY] == second["values"][DAY] and first["values"][WHO] != second["values"][WHO]
    return first, second


def test_recusa_a_mesma_pessoa_em_duas_salas_na_mesma_data(db, monkeypatch):
    first, second = _two_rooms(db, monkeypatch)
    person = first["values"][WHO]
    assert "noutra linha do rascunho" in _change(db, monkeypatch, second, **{WHO: person, LOCK: "1"})
    assert _items(db)[1]["values"] == second["values"]
    # Mudar de sala: primeiro deixa-se a outra linha vazia.
    _change(db, monkeypatch, first, **{WHO: ""})
    assert "profile_success" in _change(db, monkeypatch, second, **{WHO: person})


@pytest.mark.parametrize("lock", ["0", "1"])
def test_publicar_recusa_a_pessoa_repetida_mesmo_fixada_ou_avisada(db, monkeypatch, lock):
    first, second = _two_rooms(db, monkeypatch)
    # Uma linha gravada antes da correção, já com a pessoa repetida e o aviso.
    assert "Já tem um lugar nesta função e data." in second["values"][OUT]
    row = db.scalar(select(ProcessRecord).where(ProcessRecord.record_id == second["record_id"]))
    row.values_json = json.dumps({**json.loads(row.values_json), WHO: first["values"][WHO], LOCK: lock})
    db.commit()
    location = _act(db, monkeypatch, PUBLISH)
    assert "Nada foi publicado" in location and "já tem um lugar nesta função e data" in location
    assert _scale(db) == []


def test_o_ecra_recebe_a_funcao_da_linha_so_no_rascunho(db):
    settings = [{"key": key, "menu_config": _config(db, key)} for key in (RUNS, SCALE_MENU, ITEMS)]
    keys = {item["key"]: drafts.draft_role_field_keys(item["key"], item["menu_config"], settings) for item in settings}
    assert keys == {ITEMS: [ROLE], RUNS: [], SCALE_MENU: []}
    assert drafts.draft_role_field_keys(ITEMS, _config(db, ITEMS), []) == []


def test_gerar_de_novo_mantem_o_fixado_e_o_trocado(db, monkeypatch):
    run = _generate(db, monkeypatch)
    items = _items(db)
    _change(db, monkeypatch, items[0], **{LOCK: "1"})
    _change(db, monkeypatch, items[3], **{WHO: "Bia"})
    location = _save(db, monkeypatch, RUNS, run["values"], record_id=run["record_id"])
    assert "2 mantidos da versão anterior" in location
    after = _who(db)
    assert (after["2027-01-03"], after["2027-01-24"]) == ("Ana", "Bia")
    assert list(after) == sorted(after) and len(after) == 5
    assert sorted(name for name in after.values() if name) == ["Ana", "Bia", "Caio", "Duda"]
    _save(db, monkeypatch, RUNS, run["values"], record_id=run["record_id"])
    assert _who(db) == after


def test_desligar_fixar_volta_a_dar_o_lugar_ao_motor(db, monkeypatch):
    run = _generate(db, monkeypatch)
    _change(db, monkeypatch, _items(db)[0], **{LOCK: "1"})
    fixed = _items(db)[0]
    # O browser nao envia a caixa desligada.
    values = {key: value for key, value in fixed["values"].items() if key != LOCK}
    _save(db, monkeypatch, ITEMS, values, record_id=fixed["record_id"])
    assert _items(db)[0]["values"].get(LOCK) != "1"
    location = _save(db, monkeypatch, RUNS, run["values"], record_id=run["record_id"])
    assert "mantidos" not in location


def test_vazio_de_proposito_nao_volta_a_ser_preenchido(db, monkeypatch):
    run = _generate(db, monkeypatch)
    _change(db, monkeypatch, _items(db)[0], **{WHO: ""})
    _save(db, monkeypatch, RUNS, run["values"], record_id=run["record_id"])
    assert _who(db)["2027-01-03"] == ""


def test_inativar_descarta_e_reativar_calcula_de_novo(db, monkeypatch):
    run = _generate(db, monkeypatch)
    _change(db, monkeypatch, _items(db)[0], **{WHO: "Duda"})
    _save(db, monkeypatch, RUNS, {}, record_id=run["record_id"], action="toggle_status", state="inativo")
    assert _items(db) == [] and len(_items(db, "inativo")) == 5
    _save(db, monkeypatch, RUNS, {}, record_id=run["record_id"], action="toggle_status", state="ativo")
    assert _who(db)["2027-01-03"] == "Ana" and _items(db, "inativo") == []


def test_lider_so_gera_e_ajusta_o_seu_departamento(db, monkeypatch):
    own, other = (DepartmentRecordScope(frozenset({name}), frozenset({DEPT}), 1) for name in ("dep um", "dep dois"))
    assert "profile_error" in _save(db, monkeypatch, RUNS, RUN, scope=other)
    assert _items(db) == []
    assert "profile_success" in _save(db, monkeypatch, RUNS, RUN, scope=own)
    first = _items(db)[0]
    location = _save(db, monkeypatch, ITEMS, {**first["values"], WHO: "Bia"}, record_id=first["record_id"], scope=other)
    assert "Registo não encontrado" in location and _items(db)[0]["values"] == first["values"]


def test_departamentos_nao_se_misturam(db, monkeypatch):
    _generate(db, monkeypatch)
    before = _who(db)
    _save(db, monkeypatch, RUNS, {**RUN, DEPT: "Dep Dois"})
    others = [item["values"] for item in _items(db) if item["values"][DEPT] == "Dep Dois"]
    assert {values.get(WHO) for values in others} <= {"Fred", None} and others
    assert {i["values"][DAY]: i["values"].get(WHO, "") for i in _items(db) if i["values"][DEPT] == "Dep Um"} == before


def test_motor_conta_os_mantidos_no_tamanho_da_ronda():
    people = tuple(Person(number, f"P{number}", frozenset({"Alfa"}), priority=number) for number in range(1, 5))
    data = {"people": people, "needs": (Need("Alfa", 6, 1),), "start": date(2027, 1, 1)}
    kept = tuple(Published(date(2027, 1, day), "Alfa", person) for day, person in ((3, 1), (10, 2), (17, 3), (24, 4)))
    result = generate(ScaleInput(**data, published=kept, kept=kept))
    assert [decision.slot.date for decision in result.decisions] == [date(2027, 1, 31)]
    assert result.rounds[("Alfa", 6)] == generate(ScaleInput(**data)).rounds[("Alfa", 6)]


# ###################################################################################
# PUBLICAR E ANULAR
# ###################################################################################
def _scale(session, state="ativo"):
    records = list_process_records(session, entity_id=1, menu_key=SCALE_MENU, state=state)
    return sorted(records, key=lambda record: record["values"][DAY])


def _act(session, monkeypatch, action, **change):
    run = list_process_records(session, entity_id=1, menu_key=RUNS)[0]
    return _save(session, monkeypatch, RUNS, {**run["values"], ACTION: action, **change}, record_id=run["record_id"])


def _published(session, monkeypatch):
    _generate(session, monkeypatch)
    location = _act(session, monkeypatch, PUBLISH)
    assert "profile_success" in location, location
    return location


def _served(session):
    return {record["values"][DAY]: record["values"][WHO] for record in _scale(session)}


def _next(session):
    return load_scale_input(session, entity_id=1, menu_key=SCALE_MENU, department_id=1, start=date(2027, 2, 1)).data


FIRST_ROUND = {"2027-01-03": "Ana", "2027-01-10": "Bia", "2027-01-17": "Caio", "2027-01-24": "Duda"}


def test_publicar_cria_os_registos_completos_e_fecha_o_pedido(db, monkeypatch):
    location = _published(db, monkeypatch)
    assert "4 registos criados, 1 lugar vazio ficou de fora" in location
    assert _served(db) == FIRST_ROUND
    first = _scale(db)[0]
    assert {key: value for key, value in first["values"].items() if key != ORIGIN_KEY} == {
        DEPT: "Dep Um", WHO: "Ana", ROLE: "Alfa", PERIOD: "janeiro", DAY: "2027-01-03",
    }
    assert first["created_by_user_id"] == 1
    run = list_process_records(db, entity_id=1, menu_key=RUNS)[0]
    assert run["state"] == "inativo" and run["values"][STATUS].startswith("Publicado em 01/01/2027: 4 registos")
    assert _items(db) == [] and len(_items(db, "inativo")) == 5


def test_publicar_duas_vezes_ou_reativar_nao_cria_a_dobrar(db, monkeypatch):
    _published(db, monkeypatch)
    assert "já foi publicado" in _act(db, monkeypatch, PUBLISH)
    run = list_process_records(db, entity_id=1, menu_key=RUNS)[0]
    assert "já foi publicado" in _save(db, monkeypatch, RUNS, {}, record_id=run["record_id"], action="toggle_status",
                                       state="ativo")
    assert len(_scale(db)) == 4 and list_process_records(db, entity_id=1, menu_key=RUNS)[0]["state"] == "inativo"


def test_pedido_publicado_nao_muda_ao_guardar(db, monkeypatch):
    _published(db, monkeypatch)
    before = list_process_records(db, entity_id=1, menu_key=RUNS)[0]
    _save(db, monkeypatch, RUNS, {**before["values"], START: "2027-05-01", STATUS: "x", "process_state": "inativo"},
          record_id=before["record_id"])
    assert list_process_records(db, entity_id=1, menu_key=RUNS)[0]["values"] == before["values"]


def test_so_se_publica_o_que_foi_calculado_e_revisto(db, monkeypatch):
    assert "Calcule e reveja" in _save(db, monkeypatch, RUNS, {**RUN, ACTION: PUBLISH})
    _generate(db, monkeypatch)
    assert "Mudou as datas" in _act(db, monkeypatch, PUBLISH, **{START: "2027-01-08"})
    assert "não está publicado" in _act(db, monkeypatch, UNDO)
    assert _scale(db) == []


def _absence(session, name_id, day):
    session.add(User(id=name_id * 100, member_id=name_id * 10, login_email=f"u{name_id}@x.pt", password_hash="x"))
    session.add(ProcessRecord(entity_id=1, menu_key="ausencias_x", record_id=f"a{name_id}", state="ativo", section_key="",
                              values_json=json.dumps({"a_de": day}), created_by_user_id=name_id * 100))
    session.commit()


def test_ausencia_nova_para_tudo_ate_o_lider_fixar(db, monkeypatch):
    _generate(db, monkeypatch)
    _absence(db, 2, "2027-01-10")
    location = _act(db, monkeypatch, PUBLISH)
    assert "Nada foi publicado" in location and "10/01/2027, Alfa: Bia: ausente nesta data." in location
    assert _scale(db) == [] and len(_items(db)) == 5
    _change(db, monkeypatch, _items(db)[1], **{LOCK: "1"})
    assert "Escala publicada" in _act(db, monkeypatch, PUBLISH)


def test_quem_perdeu_a_funcao_ou_saiu_nao_e_publicado_nem_fixado(db, monkeypatch):
    _generate(db, monkeypatch)
    _change(db, monkeypatch, _items(db)[0], **{LOCK: "1"})
    links = {row.entity_member_id: row for row in db.scalars(select(EntityDepartmentMembership))}
    links[1].positions, links[2].is_active = ["Beta"], False
    db.commit()
    location = _act(db, monkeypatch, PUBLISH)
    assert "Ana já não tem esta função" in location and "Bia já não está neste departamento" in location
    assert _scale(db) == []


def test_lugar_ocupado_entretanto_nao_grava_nada(db, monkeypatch):
    _generate(db, monkeypatch)
    _record(db, SCALE_MENU, {DEPT: "Dep Um", WHO: "Duda", ROLE: "Alfa", DAY: "2027-01-10"})
    db.commit()
    assert "10/01/2027, Alfa: o lugar já está preenchido" in _act(db, monkeypatch, PUBLISH)
    assert len(_scale(db)) == 1


def test_regras_de_duplicado_e_vaga_da_escala_valem_ao_publicar():
    rules = publish._Rules({"unique_fields": [WHO, DAY], "single_slot_fields": [ROOM, DAY]},
                           [{"values": {WHO: "Ana", ROOM: "Sala 1", DAY: "2027-01-03"}}])
    assert "registo igual" in rules.problem({WHO: "ana", DAY: "2027-01-03"})
    assert "vaga" in rules.problem({WHO: "Bia", ROOM: "Sala 1", DAY: "2027-01-03"})
    assert rules.problem({WHO: "Bia", DAY: "2027-01-03"}) == ""
    assert "registo igual" in rules.problem({WHO: "Bia", DAY: "2027-01-03"})


def test_troca_ja_avisada_publica_se(db, monkeypatch):
    _generate(db, monkeypatch)
    _change(db, monkeypatch, _items(db)[1], **{WHO: "Ana"})
    _act(db, monkeypatch, PUBLISH)
    assert _served(db) == {**FIRST_ROUND, "2027-01-10": "Ana"}


def test_datas_passadas_ficam_de_fora(db, monkeypatch):
    _generate(db, monkeypatch)
    monkeypatch.setattr(drafts, "_today", lambda: date(2027, 1, 10))
    assert "1 lugar de data passada ficou de fora" in _act(db, monkeypatch, PUBLISH)
    assert list(_served(db)) == ["2027-01-10", "2027-01-17", "2027-01-24"]


def test_campo_obrigatorio_que_ninguem_preenche_para_a_publicacao(db, monkeypatch):
    _generate(db, monkeypatch)
    row = db.scalar(select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == SCALE_MENU))
    config = json.loads(row.menu_config)
    config["additional_fields"].append({"key": "c_novo", "label": "Novo", "field_type": "number", "is_required": True})
    row.menu_config = json.dumps(config)
    db.commit()
    assert "não preenche: Novo" in _act(db, monkeypatch, PUBLISH)
    assert _scale(db) == []


@pytest.mark.parametrize("change", [
    {"can_act_on_menu_v1": lambda *a, **k: k["action"] != "criar"},
    {"record_scope_for_menu_v1": lambda *a, **k: ""},
    {"object_field_levels_v1": lambda *a, **k: {DEPT: True, WHO: False}},
    {"record_scope_for_menu_v1": lambda *a, **k: DEPARTMENT_RECORD_SCOPE_V1,
     "load_department_record_scope_v1":
         lambda *a, **k: DepartmentRecordScope(frozenset({"dep dois"}), frozenset({DEPT}), 1, own_too=True)},
])
def test_publicar_exige_criar_na_escala_nesse_departamento(db, monkeypatch, change):
    _generate(db, monkeypatch)
    for name, value in change.items():
        monkeypatch.setattr(publish, name, value)
    assert "não permite criar" in _act(db, monkeypatch, PUBLISH)
    assert _scale(db) == [] and len(_items(db)) == 5


def test_anular_exige_editar_na_escala(db, monkeypatch):
    _published(db, monkeypatch)
    monkeypatch.setattr(publish, "can_act_on_menu_v1", lambda *a, **k: k["action"] != "editar")
    assert "não permite editar" in _act(db, monkeypatch, UNDO)
    assert len(_scale(db)) == 4


def _edit_scale(session, monkeypatch, record, **change):
    config = _config(session, SCALE_MENU)
    config["additional_fields"].insert(0, {"key": "c_aba", "field_type": "header"})
    monkeypatch.setitem(globals(), "_config", lambda *a: config)
    return _save(session, monkeypatch, SCALE_MENU, {**record["values"], **change}, record_id=record["record_id"])


def test_anular_so_toca_nos_futuros_que_ninguem_alterou(db, monkeypatch):
    _published(db, monkeypatch)
    _record(db, SCALE_MENU, {DEPT: "Dep Um", WHO: "Ana", ROLE: "Alfa", DAY: "2027-03-07"})
    with monkeypatch.context() as patch:
        assert "profile_success" in _edit_scale(db, patch, _scale(db)[2], **{WHO: "Duda"})
    assert ORIGIN_KEY in _scale(db)[2]["values"]
    monkeypatch.setattr(drafts, "_today", lambda: date(2027, 1, 3))
    location = _act(db, monkeypatch, UNDO)
    assert "2 registos passaram a inativos" in location and "alterado à mão" in location and "de hoje" in location
    assert _served(db) == {"2027-01-03": "Ana", "2027-01-17": "Duda", "2027-03-07": "Ana"}
    assert len(_scale(db, "inativo")) == 2


def test_anular_permite_calcular_e_publicar_outra_vez(db, monkeypatch):
    _published(db, monkeypatch)
    _act(db, monkeypatch, UNDO)
    assert _scale(db) == []
    run = list_process_records(db, entity_id=1, menu_key=RUNS)[0]
    assert run["values"][STATUS].startswith("Anulado em") and "não está publicado" in _act(db, monkeypatch, UNDO)
    _save(db, monkeypatch, RUNS, {}, record_id=run["record_id"], action="toggle_status", state="ativo")
    _act(db, monkeypatch, PUBLISH)
    assert _served(db) == FIRST_ROUND


def test_anular_sem_registos_futuros_nao_muda_nada(db, monkeypatch):
    _published(db, monkeypatch)
    monkeypatch.setattr(drafts, "_today", lambda: date(2027, 2, 1))
    assert "já não tem registos futuros" in _act(db, monkeypatch, UNDO)
    assert len(_scale(db)) == 4


def test_a_geracao_seguinte_continua_a_fila_publicada(db, monkeypatch):
    _generate(db, monkeypatch, **{CLOSED: "24/01/2027, 31/01/2027"})
    # A Ronda chega a fevereiro; publica-se só o que se reviu até Caio.
    for item in _items(db)[3:]:
        _change(db, monkeypatch, item, **{WHO: ""})
    _act(db, monkeypatch, PUBLISH)
    data = _next(db)
    assert data.turns == {("Alfa", 6): (1, 2, 3)} and not data.owed and not data.paid
    assert generate(data).decisions[0].person_id == 4


def test_registos_sem_origem_nao_movem_a_fila(db):
    _record(db, SCALE_MENU, {DEPT: "Dep Um", WHO: "Bia", ROLE: "Alfa", DAY: "2027-01-03"})
    data = _next(db)
    assert not data.turns and not data.communion_history and len(data.published) == 1


def test_troca_a_mao_gasta_a_vez_de_quem_ficou_e_quem_saiu_espera(db, monkeypatch):
    _generate(db, monkeypatch)
    _change(db, monkeypatch, _items(db)[1], **{WHO: "Duda"})
    _act(db, monkeypatch, PUBLISH)
    data = _next(db)
    # Duda já estava na fila depois: a vez que lhe tocava anula a que gastou na troca.
    assert data.turns == {("Alfa", 6): (1, 2, 3, 4)} and data.owed == {("Alfa", 6): (2,)} and not data.paid
    assert [d.person_id for d in generate(data).decisions] == [2, 1, 3, 4]


def test_trocas_cruzadas_anulam_se(db, monkeypatch):
    _generate(db, monkeypatch)
    _change(db, monkeypatch, _items(db)[0], **{WHO: "Bia"})
    _change(db, monkeypatch, _items(db)[1], **{WHO: "Ana"})
    _act(db, monkeypatch, PUBLISH)
    data = _next(db)
    assert not data.owed and not data.paid


def test_quem_entrou_por_troca_vai_para_o_fim_e_a_fila_nao_salta():
    team = tuple(Person(number, f"P{number}", frozenset({"Alfa"}), priority=number) for number in range(1, 5))
    group = ("Alfa", 6)
    result = generate(ScaleInput(team, (Need("Alfa", 6, 1),), date(2027, 2, 1), turns={group: (1, 2)},
                                 owed={group: (2,)}, paid={group: (3,)}))
    assert [decision.person_id for decision in result.decisions] == [2, 4, 1, 3]
    assert result.cursors[group] == 1


def test_ceia_e_lacunas_publicadas_contam_para_o_ciclo(db):
    for day, name, intent, communion in (("2027-01-03", "Ana", "communion", True), ("2027-01-10", "Bia", "gap", False)):
        origin = {"run": "x", "at": 0, "mark": "", "person": name, "intent": intent, "turn": False, "communion": communion}
        _record(db, SCALE_MENU, {DEPT: "Dep Um", WHO: name, ROLE: "Alfa", DAY: day, ORIGIN_KEY: json.dumps(origin)})
    data = _next(db)
    assert data.communion_history == {"Alfa": (1,)} and data.gap_history == {("Alfa", 6): (2,)} and not data.turns
