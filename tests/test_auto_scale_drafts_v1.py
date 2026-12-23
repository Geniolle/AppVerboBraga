"""Rascunho da escala: guardar uma geração calcula-o, e o líder ajusta-o antes de publicar."""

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
from appgenesis.services.auto_scale import drafts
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
LOCK, REASON, OTHERS, OUT = "custom_fixar", "custom_motivo", "custom_outros_candidatos", "custom_quem_ficou_de_fora"
MENUS = {"slots": "lugares_da_escala", "conflicts": "incompatibilidades_da_escala", "absences": "ausencias_x"}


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
        {"key": DAY, "label": "Data", "field_type": "date"},
    ],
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


@pytest.fixture()
def db(monkeypatch):
    monkeypatch.setattr(drafts, "_today", lambda: date(2027, 1, 1))
    monkeypatch.setattr(process_data, "object_field_levels_v1", lambda *a, **k: None)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (Entity, EntityMenuData, SidebarMenuSetting, Department, ProcessRecord, User, EntityMember,
                  EntityDepartmentMembership):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add(Entity(id=1, name="Entidade Teste"))
        session.add_all([Department(id=1, entity_id=1, name="Dep Um", is_active=True),
                         Department(id=2, entity_id=1, name="Dep Dois", is_active=True)])
        for key, config in ((SCALE_MENU, SCALE), ("equipa_x", TEAM), ("ausencias_x", ABSENCES)):
            session.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=key, menu_config=json.dumps(config)))
        session.commit()
        menus_script.create_menus(session, scale_key=SCALE_MENU, team_key="equipa_x", entity_id=1)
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
        process_data, "record_scope_for_menu_v1", lambda *a, **k: DEPARTMENT_RECORD_SCOPE_V1 if scope else "todos"
    )
    monkeypatch.setattr(process_data, "load_department_record_scope_v1", lambda *a, **k: scope)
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
    for menu_key, columns in ((RUNS, [DEPT, "A partir de", "Datas sem culto (dia/mês/ano)"]),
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
    for menu_key, keys in ((RUNS, {SUMMARY}), (ITEMS, {REASON, OTHERS, OUT})):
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
    assert "já está neste lugar" in _change(db, monkeypatch, second, **{WHO: first["values"][WHO]})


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
