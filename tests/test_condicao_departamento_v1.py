"""Condicao do perfil "Registos do departamento da funcao": departamentos e cargo vem da funcao."""

import json
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from appgenesis.models import Entity, SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import access_filter as af
from appgenesis.services.department_record_scope import department_field_keys_v1, load_department_record_scope_v1
from appgenesis.services.process_records_service import (
    create_process_record,
    list_process_records,
    uses_entity_records_v1,
)

MENU, TAB, DEPT = "processo_x", "aba_x", "campo_dep"
LIDER, OUTRO_LIDER, COLABORADOR = 1, 2, 3
CARGO_LIDER, CARGO_COLABORADOR = "r1", "r2"
SETTING = {
    "menu_config": {"shared_records": True},
    "process_field_options": [
        {"key": DEPT, "label": "Departamento", "field_type": "list", "list_source_type": "automatic_sessions",
         "automatic_source_field_key": "custom_departamentos"},
        {"key": "obs", "label": "Obs", "field_type": "text"},
    ],
}


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _function(key, profile, department, role, user_ids=()):
    return {"key": key, "status": "ativo", "system_profile": "default", "user_ids": list(user_ids),
            "authorization_profiles": [profile], "department_id": department, "role_id": role}


def _profile(key, condition):
    return {"key": key, "status": "ativo", "menu_origin": MENU, "authorization_level": "v2:exibir,criar,editar",
            "condicao": condition, "objeto": f"{MENU}.{DEPT},{MENU}.obs"}


@pytest.fixture()
def db(monkeypatch):
    engine = create_engine("sqlite://")
    for model in (Entity, User, Department, EntityMember, EntityDepartmentMembership, SidebarMenuSetting, ProcessRecord):
        model.__table__.create(engine)
    state = {
        "functions": [_function("lideres", "perfil_dep", af.ALL_DEPARTMENTS_VALUE, CARGO_LIDER)],
        "profiles": [_profile("perfil_dep", af.DEPARTMENT_CONDITION_V1)],
    }

    class _Functions:
        def __init__(self, *a):
            pass

        def list_rows(self, *a, **k):
            return state["functions"]

    class _Profiles(_Functions):
        def list_rows(self, *a, **k):
            return state["profiles"]

    monkeypatch.setattr(af, "FunctionsAdminRepository", _Functions)
    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Profiles)
    monkeypatch.setattr(af, "user_system_type_v1", lambda *a: "default")
    monkeypatch.setattr(
        af, "active_role_values",
        lambda *a: {CARGO_LIDER: {"Responsável"}, CARGO_COLABORADOR: {"Colaborador"}},
    )
    with Session(engine) as session:
        session.add(Entity(id=1, entity_number=1001, name="Teste"))
        session.add_all([
            Department(id=1, entity_id=1, name="Crianças", is_active=True),
            Department(id=2, entity_id=1, name="Louvor", is_active=True),
        ])
        for key in (LIDER, OUTRO_LIDER, COLABORADOR):
            session.add(EntityMember(entity_id=1, id=key, full_name=f"P{key}", primary_phone=f"9{key}", legacy_member_id=key))
            session.add(User(id=key, member_id=key, login_email=f"u{key}@x.pt", password_hash="x", account_status="active"))
        links = [(LIDER, 1, "Responsável"), (LIDER, 2, "Colaborador"),
                 (OUTRO_LIDER, 2, "Responsável"), (COLABORADOR, 1, "Colaborador")]
        for index, (person, department, role) in enumerate(links, start=1):
            session.add(EntityDepartmentMembership(
                entity_id=1, id=index, entity_member_id=person, department_id=department, role_name=role, is_active=True
            ))
        for department in ("Crianças", "Louvor"):
            create_process_record(
                session, entity_id=1, menu_key=MENU, values={DEPT: department}, section_key=TAB, created_by_user_id=99
            )
        session.commit()
        yield session, state


def _visible(session, user_id):
    scope = load_department_record_scope_v1(
        session, entity_id=1, user_id=user_id, menu_key=MENU, process_setting=SETTING
    )
    return [
        row["values"][DEPT] for row in list_process_records(session, entity_id=1, menu_key=MENU)
        if scope.allows(row["values"], row["created_by_user_id"])
    ]


def _save(session, user_id, department, action="create", record_id=""):
    response = process_data._save_entity_process_record(
        session=session,
        submitted_form=FormData([(f"process_field__{DEPT}", department), ("process_field__obs", "novo")]),
        process_setting=SETTING, menu_key=MENU, section_key=TAB, section_field_keys=[DEPT, "obs"],
        history_action=action, record_id=record_id, entity_id=1, user_id=user_id,
    )
    return unquote_plus(response.headers["location"])


def _record_id(session, department):
    rows = list_process_records(session, entity_id=1, menu_key=MENU)
    return next(row["record_id"] for row in rows if row["values"][DEPT] == department)


def _scope(session, user_id):
    return af.record_scope_for_menu_v1(session, entity_id=1, user_id=user_id, menu_key=MENU)


def test_cada_um_so_ve_o_departamento_onde_tem_a_funcao(db):
    session, _ = db
    assert _scope(session, LIDER) == "departamento"
    assert _visible(session, LIDER) == ["Crianças"]
    assert _visible(session, OUTRO_LIDER) == ["Louvor"]


def test_sem_o_cargo_da_funcao_nao_ha_acesso(db):
    session, _ = db
    assert _scope(session, COLABORADOR) == ""
    assert _visible(session, COLABORADOR) == []


def test_o_cargo_vem_da_funcao_e_nao_do_codigo(db):
    session, state = db
    state["functions"] = [_function("equipa", "perfil_dep", "1", CARGO_COLABORADOR)]
    assert _visible(session, COLABORADOR) == ["Crianças"]
    assert _scope(session, LIDER) == ""


def test_funcao_so_com_cargo_vale_nos_departamentos_da_pessoa(db):
    session, state = db
    state["functions"] = [_function("lideres", "perfil_dep", None, CARGO_LIDER)]
    assert _scope(session, LIDER) == "departamento"
    assert _visible(session, LIDER) == ["Crianças"]
    assert _visible(session, OUTRO_LIDER) == ["Louvor"]


def test_funcao_so_com_cargo_em_contactos_de_colaboradores(db):
    session, state = db
    state["functions"] = [_function("colaboradores", "perfil_dep", None, CARGO_COLABORADOR)]
    assert _visible(session, COLABORADOR) == ["Crianças"]
    assert sorted(_visible(session, LIDER)) == ["Louvor"]
    assert _visible(session, OUTRO_LIDER) == []


def test_funcao_generica_filtra_so_pelos_departamentos_da_pessoa(db):
    session, state = db
    state["functions"] = [_function("generica", "perfil_dep", None, None)]
    assert sorted(_visible(session, LIDER)) == ["Crianças", "Louvor"]
    assert _visible(session, OUTRO_LIDER) == ["Louvor"]
    assert _visible(session, COLABORADOR) == ["Crianças"]


def test_funcao_so_com_departamento_vale_para_todos_os_cargos_dele(db):
    session, state = db
    state["functions"] = [_function("crianças", "perfil_dep", "1", None)]
    assert _visible(session, LIDER) == ["Crianças"]
    assert _visible(session, COLABORADOR) == ["Crianças"]
    assert _visible(session, OUTRO_LIDER) == []


def test_pessoa_sem_vinculo_nao_ve_registos_mesmo_com_funcao_generica(db):
    session, state = db
    state["functions"] = [_function("generica", "perfil_dep", None, None)]
    session.add(EntityMember(entity_id=1, id=99, full_name="P99", primary_phone="999", legacy_member_id=99))
    session.add(User(id=99, member_id=99, login_email="u99@x.pt", password_hash="x", account_status="active"))
    session.commit()
    assert _visible(session, 99) == []


def test_funcao_sem_nada_e_so_a_pessoa_com_perfil_ve_os_seus_departamentos(db):
    session, state = db
    state["functions"] = [_function("manual", "perfil_dep", None, None, user_ids=[COLABORADOR])]
    assert _visible(session, COLABORADOR) == ["Crianças"]
    assert sorted(_visible(session, LIDER)) == ["Crianças", "Louvor"]


def test_perfil_com_todos_os_registos_prevalece(db):
    session, state = db
    state["profiles"].append(_profile("perfil_todos", "todos_registos"))
    state["functions"].append(_function("consulta", "perfil_todos", None, None, user_ids=[LIDER]))
    assert _scope(session, LIDER) == "todos"


def test_criar_so_no_proprio_departamento(db):
    session, _ = db
    assert "profile_success" in _save(session, LIDER, "Crianças")
    assert "só permite registos dos departamentos" in _save(session, LIDER, "Louvor")
    assert len(list_process_records(session, entity_id=1, menu_key=MENU)) == 3


@pytest.mark.parametrize("action", ["update", "toggle_status", "delete"])
def test_registo_de_outro_departamento_nao_se_altera(db, action):
    session, _ = db
    assert "Registo não encontrado." in _save(session, LIDER, "Crianças", action, _record_id(session, "Louvor"))


def test_nao_passa_o_registo_para_outro_departamento(db):
    session, _ = db
    record_id = _record_id(session, "Crianças")
    assert "só permite registos dos departamentos" in _save(session, LIDER, "Louvor", "update", record_id)
    assert "profile_success" in _save(session, LIDER, "Crianças", "update", record_id)


def test_campo_do_departamento_reconhece_se_pela_fonte():
    assert department_field_keys_v1(SETTING) == {DEPT}
    manual = {"process_field_options": [{"key": DEPT, "field_type": "list", "list_source_type": "manual"}]}
    assert department_field_keys_v1(manual) == frozenset()


def test_registos_partilhados_sao_opcao_do_menu():
    assert uses_entity_records_v1(MENU, {"shared_records": True}) is True
    assert uses_entity_records_v1(MENU, json.loads("{}")) is False
    assert uses_entity_records_v1("ensaio", None) is True
