"""Listas "Pessoas do mesmo departamento" e "Cargos do departamento" num registo: opcoes, privacidade, validacao no servidor e filtro no ecra."""

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from appgenesis.models import SidebarMenuSetting
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.services.contactos_view import STATE_STORAGE_KEY
from appgenesis.services.department_people import (
    list_department_people_options,
    list_department_role_options,
    roles_not_assigned_to_person_v1,
)
from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1, DepartmentRecordScope
from appgenesis.services.page import _decorate_sidebar_list_field_options_v1
from appgenesis.services.process_records_service import create_process_record, list_process_records

ROOT = Path(__file__).resolve().parents[1]
MENU, TAB, DEPT, PERSON, ROLE = "processo_x", "aba_x", "campo_dep", "campo_pessoa", "campo_cargo"


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _roles(*names):
    return json.dumps({"quantity__sessoes__mult": json.dumps([{"campo": name} for name in names])})


def _setting(**extra):
    return {
        "key": MENU,
        "menu_config": {"shared_records": True},
        "process_field_options": [
            {"key": DEPT, "label": "Departamento", "field_type": "list", "list_source_type": "active_departments"},
            {"key": PERSON, "label": "Pessoa", "field_type": "list", "list_source_type": "department_members"},
            {"key": ROLE, "label": "Função", "field_type": "list", "list_source_type": "department_roles"},
        ],
        **extra,
    }


@pytest.fixture()
def db(monkeypatch):
    monkeypatch.setattr("appgenesis.menu_settings._active_owner_entity_id", lambda session: None)
    engine = create_engine("sqlite://")
    for model in (Department, EntityMember, EntityDepartmentMembership, SidebarMenuSetting, ProcessRecord):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add_all([
            Department(id=1, entity_id=1, name="Crianças", is_active=True, dynamic_values=_roles("Monitor(a)", "Apoio")),
            Department(id=2, entity_id=1, name="Louvor", is_active=True, dynamic_values=_roles("Bateria", "Apoio")),
            Department(id=3, entity_id=1, name="Antigo", is_active=False, dynamic_values=_roles("Porteiro")),
            Department(id=4, entity_id=2, name="Crianças", is_active=True, dynamic_values=_roles("Cozinha")),
            SidebarMenuSetting(entity_id=1, menu_key="sessoes", menu_label="Definições", menu_config=json.dumps({
                "process_quantity_fields": [{
                    "key": "mult", "mode": "multiply", "header_key": "custom_departamentos", "repeated_field_keys": ["campo"],
                }],
            })),
        ])
        people = [
            (1, 1, "Ana", {}, {1: ["Monitor(a)"]}),
            (1, 2, "Rui", {}, {1: ["Apoio"], 2: ["Bateria", "Apoio"]}),
            (1, 3, "Eva", {}, {2: None}),
            (1, 4, "Inativa", {"profile_custom_fields": {STATE_STORAGE_KEY: "inativo"}}, [1]),
            (1, 5, "Eliminada", {"deleted_at": datetime(2026, 1, 1, tzinfo=timezone.utc)}, [1]),
            (1, 6, "Suporte", {"email": "suporte.1001@suporte.genesis.invalid"}, [1]),
            (1, 7, "So antigo", {}, [3]),
            (2, 8, "Outra entidade", {}, [4]),
        ]
        link_id = 0
        for entity_id, member_id, name, extra, departments in people:
            session.add(EntityMember(entity_id=entity_id, id=member_id, full_name=name, **extra))
            for department_id in departments:
                link_id += 1
                session.add(EntityDepartmentMembership(
                    entity_id=entity_id, id=link_id, entity_member_id=member_id, department_id=department_id,
                    role_name="Colaborador", is_active=True,
                    positions=departments[department_id] if isinstance(departments, dict) else None,
                ))
        session.commit()
        yield session


def _decorated(session, setting, *, visible=(MENU,), departments_by_menu=None, field=1):
    _decorate_sidebar_list_field_options_v1(
        sidebar_menu_settings=[setting], visible_sidebar_menu_keys=set(visible), menu_process_history_map={},
        selected_entity_id=1, session=session, departments_by_menu=departments_by_menu,
        department_member_options=[{"value": "9", "label": "Perfil", "departments": "1"}],
    )
    return setting["process_field_options"][field]


def _save(session, monkeypatch, department, person, *, role="", record_id="", scope=None):
    monkeypatch.setattr(
        process_record_save, "record_scope_for_menu_v1", lambda *a, **k: DEPARTMENT_RECORD_SCOPE_V1 if scope else "todos"
    )
    monkeypatch.setattr(process_record_save, "load_department_record_scope_v1", lambda *a, **k: scope)
    monkeypatch.setattr(process_record_save, "object_field_levels_v1", lambda *a, **k: None)
    response = process_data._save_entity_process_record(
        session=session,
        submitted_form=FormData([(f"process_field__{DEPT}", department), (f"process_field__{PERSON}", person),
                                 (f"process_field__{ROLE}", role)]),
        process_setting=_setting(), menu_key=MENU, section_key=TAB, section_field_keys=[DEPT, PERSON, ROLE],
        history_action="update" if record_id else "create", record_id=record_id, entity_id=1, user_id=1,
    )
    return unquote_plus(response.headers["location"])


def test_opcoes_so_com_pessoas_ativas_da_entidade(db):
    options = list_department_people_options(db, entity_id=1)
    assert [(option["value"], option["departments"]) for option in options] == [
        ("Ana", "Crianças"), ("Eva", "Louvor"), ("Rui", "Crianças,Louvor"),
    ]


def test_formulario_recebe_pessoas_e_o_campo_do_departamento(db):
    field = _decorated(db, _setting())
    assert field["list_options"] == ["Ana", "Eva", "Rui"]
    assert field["department_field_keys"] == [DEPT]


def test_so_saem_pessoas_dos_departamentos_da_funcao(db):
    field = _decorated(db, _setting(), departments_by_menu={MENU: frozenset({"louvor"})})
    assert [(item["label"], item["departments"]) for item in field["list_option_items"]] == [
        ("Eva", "Louvor"), ("Rui", "Louvor"),
    ]


def test_quem_nao_ve_o_menu_nao_recebe_nomes(db):
    field = _decorated(db, _setting(), visible=())
    assert field["list_options"] == [] and field["list_option_items"] == []


@pytest.mark.parametrize("extra", [
    {"menu_config": {}},
    {"process_quantity_fields": [{"key": "grupo", "repeated_field_keys": [PERSON]}]},
])
def test_meus_dados_e_multiplicar_ficam_iguais(db, extra):
    field = _decorated(db, _setting(**extra))
    assert field["list_option_items"] == [{"value": "9", "label": "Perfil", "departments": "1"}]
    assert "department_field_keys" not in field


def test_servidor_so_aceita_pessoas_do_departamento_escolhido(db, monkeypatch):
    assert "profile_success" in _save(db, monkeypatch, "Crianças", "Ana")
    for person in ("Eva", "Inativa", "Suporte", "Inventada"):
        assert "não serve no departamento" in _save(db, monkeypatch, "Crianças", person)
    assert len(list_process_records(db, entity_id=1, menu_key=MENU)) == 1


def test_lider_so_escala_no_seu_departamento(db, monkeypatch):
    scope = DepartmentRecordScope(frozenset({"louvor"}), frozenset({DEPT}), 1)
    assert "profile_success" in _save(db, monkeypatch, "Louvor", "Rui", scope=scope)
    assert "profile_error" in _save(db, monkeypatch, "Crianças", "Rui", scope=scope)


def test_registo_antigo_continua_editavel_se_a_pessoa_sair(db, monkeypatch):
    create_process_record(
        db, entity_id=1, menu_key=MENU, values={DEPT: "Crianças", PERSON: "Saiu"}, section_key=TAB, created_by_user_id=1
    )
    db.commit()
    record_id = list_process_records(db, entity_id=1, menu_key=MENU)[0]["record_id"]
    assert "profile_success" in _save(db, monkeypatch, "Crianças", "Saiu", record_id=record_id)
    assert "não serve no departamento" in _save(db, monkeypatch, "Louvor", "Saiu", record_id=record_id)
    assert "profile_success" in _save(db, monkeypatch, "Louvor", "Eva", record_id=record_id)


def test_cargos_so_dos_departamentos_ativos_da_entidade(db):
    options = list_department_role_options(db, entity_id=1)
    assert [(option["value"], option["departments"]) for option in options] == [
        ("Monitor(a)", "Crianças"), ("Apoio", "Crianças,Louvor"), ("Bateria", "Louvor"),
    ]


def test_formulario_recebe_os_cargos_e_o_campo_do_departamento(db):
    field = _decorated(db, _setting(), field=2)
    assert field["list_options"] == ["Monitor(a)", "Apoio", "Bateria"]
    assert field["department_field_keys"] == [DEPT]
    # O mapa completo por departamento e so dos grupos Multiplicar.
    assert "department_role_options" not in field


def test_cargos_seguem_a_funcao_e_o_acesso_ao_menu(db):
    field = _decorated(db, _setting(), departments_by_menu={MENU: frozenset({"louvor"})}, field=2)
    assert [(item["label"], item["departments"]) for item in field["list_option_items"]] == [
        ("Bateria", "Louvor"), ("Apoio", "Louvor"),
    ]
    assert _decorated(db, _setting(), visible=(), field=2)["list_option_items"] == []


def test_cargos_num_grupo_multiplicar_ficam_iguais(db):
    setting = _setting(process_quantity_fields=[{"key": "grupo", "repeated_field_keys": [ROLE]}])
    field = _decorated(db, setting, field=2)
    assert field["department_role_options"] == {"Crianças": ["Monitor(a)", "Apoio"], "Louvor": ["Bateria", "Apoio"]}
    assert "department_field_keys" not in field and "list_option_items" not in field


def test_servidor_so_aceita_cargos_do_departamento_escolhido(db, monkeypatch):
    assert "profile_success" in _save(db, monkeypatch, "Crianças", "Ana", role="Monitor(a)")
    for role in ("Bateria", "Porteiro", "Cozinha", "Inventado"):
        assert "não existe no departamento do registo: Função" in _save(db, monkeypatch, "Crianças", "Ana", role=role)
    assert [row["values"][ROLE] for row in list_process_records(db, entity_id=1, menu_key=MENU)] == ["Monitor(a)"]


def test_registo_antigo_continua_editavel_se_o_cargo_deixar_de_existir(db, monkeypatch):
    create_process_record(
        db, entity_id=1, menu_key=MENU, values={DEPT: "Crianças", PERSON: "Rui", ROLE: "Extinto"}, section_key=TAB,
        created_by_user_id=1,
    )
    db.commit()
    record_id = list_process_records(db, entity_id=1, menu_key=MENU)[0]["record_id"]
    assert "profile_success" in _save(db, monkeypatch, "Crianças", "Rui", role="Extinto", record_id=record_id)
    assert "não está atribuída a esta pessoa" in _save(
        db, monkeypatch, "Crianças", "Ana", role="Extinto", record_id=record_id
    )
    assert "não existe no departamento" in _save(db, monkeypatch, "Louvor", "Rui", role="Extinto", record_id=record_id)
    assert "profile_success" in _save(db, monkeypatch, "Louvor", "Rui", role="Bateria", record_id=record_id)


def test_formulario_recebe_os_cargos_de_cada_pessoa(db):
    setting = _setting()
    people = _decorated(db, setting)
    assert [(item["label"], item["positions"]) for item in people["list_option_items"]] == [
        ("Ana", {"Crianças": ["Monitor(a)"]}), ("Eva", {}),
        ("Rui", {"Crianças": ["Apoio"], "Louvor": ["Bateria", "Apoio"]}),
    ]
    assert setting["process_field_options"][2]["person_field_keys"] == [PERSON]


def test_cargos_da_pessoa_so_dos_departamentos_da_funcao(db):
    field = _decorated(db, _setting(), departments_by_menu={MENU: frozenset({"louvor"})})
    assert [item["positions"] for item in field["list_option_items"]] == [{}, {"Louvor": ["Bateria", "Apoio"]}]


def test_servidor_so_aceita_cargos_atribuidos_a_pessoa(db, monkeypatch):
    assert "profile_success" in _save(db, monkeypatch, "Louvor", "Rui", role="Bateria")
    # Ana e so Monitor(a); Eva nao tem cargos; Rui e Apoio em Crianças, mas nao Monitor(a).
    for department, person, role in (
        ("Crianças", "Ana", "Apoio"), ("Louvor", "Eva", "Bateria"), ("Crianças", "Rui", "Monitor(a)"),
    ):
        assert "não está atribuída a esta pessoa" in _save(db, monkeypatch, department, person, role=role)
    assert len(list_process_records(db, entity_id=1, menu_key=MENU)) == 1


def test_sem_campo_de_pessoa_contam_todos_os_cargos_do_departamento(db):
    setting = _setting()
    del setting["process_field_options"][1]
    assert roles_not_assigned_to_person_v1(
        db, entity_id=1, process_setting=setting, values={DEPT: "Crianças", ROLE: "Apoio"}, stored_values={}
    ) == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_ecra_filtra_pelo_departamento_e_mantem_a_pessoa_gravada():
    source = (ROOT / "static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    functions = "".join(
        re.search(rf"function {name}\(.*?\n}}\n", source, re.S).group(0)
        for name in ("markDepartmentPeopleV2", "refreshDepartmentPeopleV2")
    )
    script = functions + """
const option = (value) => ({ value, dataset: {}, selected: false, hidden: false, disabled: false });
const options = ["", "Ana", "Eva", "Rui"].map(option);
const select = {
  dataset: {}, options,
  get value() { return (options.find((item) => item.selected) || options[0]).value; },
  set value(value) { options.forEach((item) => { item.selected = item.value === value; }); },
};
const department = { type: "select-one", value: "" };
const form = {
  querySelectorAll: (query) => (query.startsWith("select[") ? [select] : [department]),
};
markDepartmentPeopleV2(select, [
  { label: "Ana", departments: "Crianças" }, { label: "Eva", departments: "Louvor" }, { label: "Rui", departments: "Crianças,Louvor" },
], ["dep"]);
const shown = () => options.filter((item) => item.value && !item.disabled).map((item) => item.value).join();
const out = {};
refreshDepartmentPeopleV2(form, true); out.semDepartamento = shown();
department.value = "Crianças"; refreshDepartmentPeopleV2(form, false); out.criancas = shown();
select.value = "Ana"; department.value = "Louvor"; refreshDepartmentPeopleV2(form, true);
out.gravada = [select.value, shown()];
refreshDepartmentPeopleV2(form, false); out.trocou = [select.value, shown()];
console.log(JSON.stringify(out));
"""
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
    assert json.loads(result.stdout) == {
        "semDepartamento": "", "criancas": "Ana,Rui", "gravada": ["Ana", "Ana,Eva,Rui"], "trocou": ["", "Eva,Rui"],
    }


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_ecra_mostra_so_as_pessoas_com_a_funcao_da_linha():
    source = (ROOT / "static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    functions = "".join(
        re.search(rf"function {name}\(.*?\n}}\n", source, re.S).group(0)
        for name in ("markDepartmentPeopleV2", "refreshDepartmentPeopleV2")
    )
    script = functions + """
const options = ["", "Ana", "Eva", "Rui"].map((value) => ({ value, dataset: {}, selected: false, hidden: false, disabled: false }));
const person = {
  dataset: {}, options,
  get value() { return (options.find((item) => item.selected) || options[0]).value; },
  set value(value) { options.forEach((item) => { item.selected = item.value === value; }); },
};
const byName = { dep: { type: "select-one", value: "Crianças" }, cargo: { type: "text", value: "" } };
const form = {
  querySelectorAll: (query) => (query.startsWith("select[") ? [person] : [byName[query.match(/__(\\w+)"/)[1]]]),
};
markDepartmentPeopleV2(person, [
  { label: "Ana", departments: "Crianças", positions: { "Crianças": ["Monitor(a)", "Professor(a)"] } },
  { label: "Eva", departments: "Crianças", positions: { "Crianças": ["Professor(a)"] } },
  { label: "Rui", departments: "Crianças,Louvor", positions: { "Crianças": ["Professor(a)"], Louvor: ["Monitor(a)"] } },
], ["dep"], [], ["cargo"]);
const shown = () => options.filter((item) => item.value && !item.disabled).map((item) => item.value).join();
const out = {};
refreshDepartmentPeopleV2(form, true); out.semFuncao = shown();
byName.cargo.value = "Monitor(a)"; refreshDepartmentPeopleV2(form, true); out.monitor = shown();
byName.cargo.value = "Professor(a)"; refreshDepartmentPeopleV2(form, true); out.professor = shown();
person.value = "Eva"; byName.cargo.value = "Monitor(a)"; refreshDepartmentPeopleV2(form, true);
out.gravada = [person.value, shown()];
console.log(JSON.stringify(out));
"""
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
    assert json.loads(result.stdout) == {
        "semFuncao": "Ana,Eva,Rui", "monitor": "Ana", "professor": "Ana,Eva,Rui", "gravada": ["Eva", "Ana,Eva"],
    }


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_ecra_mostra_so_os_cargos_da_pessoa_escolhida():
    source = (ROOT / "static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    functions = "".join(
        re.search(rf"function {name}\(.*?\n}}\n", source, re.S).group(0)
        for name in ("markDepartmentPeopleV2", "refreshDepartmentPeopleV2")
    )
    script = functions + """
const makeSelect = (values) => {
  const options = ["", ...values].map((value) => ({ value, dataset: {}, selected: false, hidden: false, disabled: false }));
  return {
    dataset: {}, options,
    get value() { return (options.find((item) => item.selected) || options[0]).value; },
    set value(value) { options.forEach((item) => { item.selected = item.value === value; }); },
  };
};
const department = { type: "select-one", value: "" };
const person = makeSelect(["Ana", "Rui"]), role = makeSelect(["Monitor(a)", "Apoio", "Bateria"]);
const byName = { dep: department, pessoa: person, cargo: role };
const form = {
  // O cargo aparece antes da pessoa no ecra: a ordem dos campos e configuravel.
  querySelectorAll: (query) => (query.startsWith("select[") ? [role, person] : [byName[query.match(/__(\\w+)"/)[1]]]),
};
markDepartmentPeopleV2(person, [
  { label: "Ana", departments: "Crianças", positions: { "Crianças": ["Monitor(a)"] } },
  { label: "Rui", departments: "Crianças,Louvor", positions: { "Crianças": ["Apoio"], Louvor: ["Bateria", "Apoio"] } },
], ["dep"], []);
markDepartmentPeopleV2(role, [
  { label: "Monitor(a)", departments: "Crianças" }, { label: "Apoio", departments: "Crianças,Louvor" },
  { label: "Bateria", departments: "Louvor" },
], ["dep"], ["pessoa"]);
const shown = () => role.options.filter((item) => item.value && !item.disabled).map((item) => item.value).join();
const out = {};
department.value = "Crianças"; refreshDepartmentPeopleV2(form, false); out.semPessoa = shown();
person.value = "Ana"; refreshDepartmentPeopleV2(form, false); out.ana = shown();
role.value = "Monitor(a)"; person.value = "Rui"; refreshDepartmentPeopleV2(form, false); out.rui = [role.value, shown()];
department.value = "Louvor"; refreshDepartmentPeopleV2(form, false); out.louvor = shown();
person.value = "Ana"; refreshDepartmentPeopleV2(form, false); out.limpaPessoaECargo = [person.value, shown()];
department.value = "Crianças"; person.value = "Ana"; role.value = "Bateria"; refreshDepartmentPeopleV2(form, true);
out.gravado = [role.value, shown()];
console.log(JSON.stringify(out));
"""
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
    assert json.loads(result.stdout) == {
        "semPessoa": "", "ana": "Monitor(a)", "rui": ["", "Apoio"], "louvor": "Apoio,Bateria",
        "limpaPessoaECargo": ["", ""], "gravado": ["Bateria", "Monitor(a),Bateria"],
    }


@pytest.mark.parametrize("auto_fill, expected", [("herdado", ["Louvor"]), ("", ["Crianças", "Louvor"])])
def test_departamento_herdado_so_oferece_os_do_perfil(db, monkeypatch, auto_fill, expected):
    options = [{"value": name, "label": name} for name in ("Crianças", "Louvor")]
    monkeypatch.setattr("appgenesis.services.page.resolve_field_list_options_v1", lambda **k: options)
    setting = _setting()
    setting["process_field_options"][0] |= {
        "list_source_type": "automatic_sessions", "automatic_source_field_key": "custom_departamentos",
        "auto_fill": auto_fill,
    }
    field = _decorated(db, setting, departments_by_menu={MENU: frozenset({"louvor"})}, field=0)
    assert [option["value"] for option in field["resolved_list_options"]] == expected
