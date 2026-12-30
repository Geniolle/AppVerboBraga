"""Meus dados no app: os mesmos dados e regras do site. docs/specs/api-app-v1.md

O servico do site trata um campo em falta como vazio: gravar uma aba sem mudar nada nao pode alterar nada.
"""

from __future__ import annotations

import copy
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.app import create_app
from appgenesis.models import (
    Base,
    Department,
    Entity,
    EntityMember,
    EntityUser,
    Member,
    MemberEntity,
    SidebarMenuSetting,
    User,
)
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.routes import mobile_routes
from appgenesis.services import access_filter, mobile_profile
from appgenesis.services.auth import hash_password

API = "/api/mobile/v1"
PASSWORD = "senha-forte-1"
PASSWORD_HASH = hash_password(PASSWORD)
PESSOAL, FAMILIA, EQUIPAS = "custom_dados_pessoais", "custom_dados_familia", "custom_dados_departamento"
GENERO, FILHOS, QUANTOS, CONJUGE = "custom_genero", "custom_tem_filhos", "custom_quantos", "custom_conjuge"
PAIS, CURSO, OCULTO = "custom_pais_da_morada", "custom_curso", "custom_so_do_perfil_completo"
FILHO, IDADE = "custom_nome_do_agregado", "custom_nascimento_agregado"
DEPT, ROLE, AVAIL, LINK = "custom_departamento", "custom_funcao", "custom_disponibilidade", "custom_ligacao"
LONGO = "Território Britânico do Oceano Índico"
RULE, DEPT_RULE = "mult_custom_nome_do_agregado", "mult_custom_departamento"
STORED_ROWS = f"quantity__meu_perfil__{RULE}"


def _list(key, label, options):
    return {"key": key, "label": label, "field_type": "list",
            "resolved_list_options": [{"value": item, "label": item} for item in options]}


FIELDS = [
    {"key": PESSOAL, "label": "Dados pessoais", "field_type": "header"},
    {"key": FAMILIA, "label": "Família", "field_type": "header"},
    {"key": EQUIPAS, "label": "Departamentos", "field_type": "header"},
    _list(GENERO, "Género", ["Feminino", "Masculino"]),
    _list(FILHOS, "Tem filhos?", ["Sim", "Não"]),
    {"key": QUANTOS, "label": "Quantos filhos", "field_type": "number", "size": 2},
    {"key": CONJUGE, "label": "Cônjuge", "field_type": "nome"},
    _list(PAIS, "País da morada", ["Portugal", LONGO]),
    {"key": CURSO, "label": "Curso feito", "field_type": "flag"},
    {"key": OCULTO, "label": "Só no perfil completo", "field_type": "text"},
    {"key": FILHO, "label": "Nome", "field_type": "nome", "is_required": True},
    {"key": IDADE, "label": "Data de nascimento do filho", "field_type": "date"},
    {"key": DEPT, "label": "Departamento", "field_type": "text"},
    {"key": ROLE, "label": "Cargo", "field_type": "text"},
    _list(AVAIL, "Disponibilidade", ["1 vez ao mês", "2 vezes ao mês"]),
    {"key": LINK, "label": "Ligação de escala", "field_type": "list", "resolved_list_options": [
        {"value": "2", "label": "Rui", "departments": "1"}]},
]
TABS = {
    PESSOAL: ["nome", "telefone", "email", "data_nascimento", GENERO, FILHOS, QUANTOS, CONJUGE, PAIS, CURSO, OCULTO],
    FAMILIA: [FILHO, IDADE],
    EQUIPAS: [DEPT, ROLE, AVAIL, LINK],
}
BUILTIN = [("nome", "Nome"), ("telefone", "Telefone"), ("email", "Email"), ("data_nascimento", "Data de nascimento")]


def _setting(hidden=()):
    rows = [{"field_key": key, "header_key": tab} for tab, keys in TABS.items() for key in keys if key not in hidden]
    fields = [item for item in FIELDS if item["key"] not in hidden]
    rules = [{
        "key": f"regra_{target}", "operator": "equals", "trigger_field_key": FILHOS, "trigger_value": "Sim",
        "field_key": target, "target_type": "field",
    } for target in (QUANTOS, FILHO)]
    return {
        "key": "meu_perfil", "label": "Meus dados",
        "process_field_options": [{"key": key, "label": label} for key, label in BUILTIN] + copy.deepcopy(fields),
        "process_additional_fields": copy.deepcopy(fields),
        "process_visible_fields": [row["field_key"] for row in rows],
        "process_visible_field_rows": rows,
        "process_subsequent_fields": rules, "subsequent_fields": rules,
        "process_quantity_fields": [
            {"key": RULE, "label": "Filhos", "item_label": "Filho", "mode": "multiply", "max_items": 10,
             "repeated_field_keys": [FILHO, IDADE], "quantity_field_key": QUANTOS},
            {"key": DEPT_RULE, "label": "Departamentos", "mode": "multiply", "max_items": 10,
             "repeated_field_keys": [DEPT, ROLE, AVAIL, LINK], "read_only_source": "contactos_departamentos",
             "read_only_fields": [DEPT, ROLE]},
        ],
    }


SAVED = {
    GENERO: "Feminino", FILHOS: "Sim", QUANTOS: "2", CONJUGE: "Rui", PAIS: LONGO, CURSO: "1", OCULTO: "fica",
    "contactos__estado": "ativo",
    STORED_ROWS: json.dumps([{FILHO: "Marta", IDADE: "2015-02-01"}, {FILHO: "João"}], ensure_ascii=False),
}


@pytest.fixture()
def env(monkeypatch):
    @compiles(JSONB, "sqlite")
    def _jsonb_sqlite(*_args, **_kwargs):
        return "JSON"

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        session.add(Entity(id=1, name="Entidade Um", entity_number=1001, profile_scope="legado", is_active=True))
        session.flush()
        session.add(Department(id=1, entity_id=1, name="Louvor", is_active=True))
        session.add(SidebarMenuSetting(entity_id=1, menu_key="meu_perfil", menu_label="Meus dados", menu_config="{}"))
        for key, name in ((1, "Ana"), (2, "Rui")):
            email = f"u{key}@x.pt"
            person = {"full_name": name, "primary_phone": f"+35191000000{key}", "email": email}
            session.add(Member(id=key, country="Portugal", birth_date=date(1990, 5, 1), whatsapp_notice_opt_in=True, **person))
            session.flush()
            session.add_all([
                MemberEntity(member_id=key, entity_id=1, status="active"),
                User(id=key, member_id=key, login_email=email, password_hash="x", account_status="active"),
                EntityMember(entity_id=1, id=key, legacy_member_id=key, country="Portugal", birth_date=date(1990, 5, 1),
                             whatsapp_notice_opt_in=True, profile_custom_fields=dict(SAVED) if key == 1 else {}, **person),
            ])
            session.flush()
            session.add_all([
                EntityUser(entity_id=1, id=key, member_id=key, login_email=email, account_status="active",
                           password_hash=PASSWORD_HASH),
                EntityDepartmentMembership(entity_id=1, id=key, entity_member_id=key, department_id=1,
                                           role_name="Colaborador", is_active=True, availability="1 vez ao mês"),
            ])
        session.flush()
        session.get(EntityDepartmentMembership, (1, 1)).scale_link_entity_member_id = 2
        session.get(EntityDepartmentMembership, (1, 2)).scale_link_entity_member_id = 1
        session.commit()

    state = {"actions": {"exibir", "editar"}, "hidden": (OCULTO,)}
    real_load = mobile_profile._load

    def _load(session, actor, *, include_records):
        processes = real_load(session, actor, include_records=include_records)
        fields = dict(session.get(EntityMember, (1, actor.user_id)).profile_custom_fields or {})
        from appgenesis.services.department_memberships import build_department_rule_items
        return {
            **processes,
            "menu_context": {**processes["menu_context"], "sidebar_menu_settings": [_setting(state["hidden"])]},
            "visible_sidebar_menu_keys": {"meu_perfil"} if "exibir" in state["actions"] else set(),
            "process_maps": {
                "actor_profile_fields": fields,
                "menu_process_quantity_values_map": {"meu_perfil": {DEPT_RULE: build_department_rule_items(
                    session, entity_id=1, entity_member_id=actor.user_id, repeated_field_keys=[DEPT, ROLE, AVAIL, LINK])}},
            },
        }

    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    monkeypatch.setattr(mobile_profile, "_load", _load)
    monkeypatch.setattr(mobile_profile, "get_sidebar_menu_settings", lambda *a, **k: [_setting()])
    monkeypatch.setattr(mobile_profile, "resolve_menu_actions_v1", lambda *a, **k: frozenset(state["actions"]))
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: [])
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: [])
    client = TestClient(create_app())
    login = client.post(f"{API}/auth/login", json={
        "email": "u1@x.pt", "password": PASSWORD, "device": {"name": "T", "platform": "android", "app_version": "1"}})
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    yield client, factory, state
    engine.dispose()


def _form(client, tab="", values=None):
    response = client.post(f"{API}/me/form", json={"tab": tab, "values": values or {}})
    assert response.status_code == 200, response.text
    return response.json()


def _save(client, tab=PESSOAL, values=None, groups=None):
    return client.post(f"{API}/me/data", json={"tab": tab, "values": values or {}, "groups": groups or {}})


def _snapshot(factory):
    with factory() as session:
        member, person = session.get(Member, 1), session.get(EntityMember, (1, 1))
        teams = [session.get(EntityDepartmentMembership, (1, key)) for key in (1, 2)]
        fields = dict(person.profile_custom_fields)
        # O servico do site guarda tambem uma copia das linhas de departamentos, que ninguem le.
        fields.pop(f"quantity__meu_perfil__{DEPT_RULE}", None)
        fields[STORED_ROWS] = json.loads(fields.get(STORED_ROWS) or "[]")
        return {
            "fields": fields,
            "columns": [(row.full_name, row.primary_phone, row.email, row.country, row.birth_date, row.whatsapp_notice_opt_in)
                        for row in (member, person)],
            "teams": [(row.availability, row.scale_link_entity_member_id, row.role_name) for row in teams],
        }


# ###################################################################################
# (1) LER
# ###################################################################################
def test_formulario_tem_as_abas_e_os_valores_do_site(env):
    client, _, _ = env
    form = _form(client)
    assert [tab["key"] for tab in form["tabs"]] == [PESSOAL, FAMILIA, EQUIPAS]
    fields = {field["key"]: field for field in form["fields"]}
    assert OCULTO not in fields
    assert (fields["data_nascimento"]["type"], fields["data_nascimento"]["value"]) == ("date", "1990-05-01")
    assert fields["nome"]["required"] and fields["telefone"]["type"] == "phone"
    assert fields[QUANTOS]["refresh"] and fields[PAIS]["value"] == LONGO
    family = _form(client, FAMILIA)["groups"][0]
    assert (family["count"], family["quantity_label"]) == (2, "Quantos filhos")
    assert [row["fields"][0]["value"] for row in family["rows"]] == ["Marta", "João"]
    team = _form(client, EQUIPAS)["groups"][0]
    editable = {field["key"] for field in team["rows"][0]["fields"] if field["editable"]}
    assert editable == {AVAIL, LINK} and not team["can_add"]


def test_regra_esconde_a_aba_sem_gravar(env):
    client, factory, _ = env
    before = _snapshot(factory)
    form = _form(client, PESSOAL, {FILHOS: "Não"})
    assert FAMILIA not in {tab["key"] for tab in form["tabs"]}
    assert QUANTOS not in {field["key"] for field in form["fields"]}
    assert _snapshot(factory) == before


# ###################################################################################
# (2) GRAVAR
# ###################################################################################
@pytest.mark.parametrize("tab", [PESSOAL, FAMILIA, EQUIPAS])
def test_gravar_sem_mudancas_nao_altera_nada(env, tab):
    client, factory, _ = env
    before = _snapshot(factory)
    response = _save(client, tab)
    assert response.status_code == 200, response.text
    assert _snapshot(factory) == before


def test_gravar_um_campo_so_muda_esse_campo(env):
    client, factory, _ = env
    before = _snapshot(factory)
    assert _save(client, values={CONJUGE: "Rui Teste"}).status_code == 200
    before["fields"][CONJUGE] = "Rui Teste"
    assert _snapshot(factory) == before


def test_mudar_o_email_atualiza_a_conta_e_mantem_a_sessao(env):
    client, factory, _ = env
    response = _save(client, values={"email": "nova@x.pt", "nome": "Ana Maria"})
    assert response.status_code == 200, response.text
    assert response.json()["user"] == {"name": "Ana Maria", "email": "nova@x.pt"}
    me = client.get(f"{API}/me")
    assert me.status_code == 200 and me.json()["user"]["email"] == "nova@x.pt"
    assert {row[2] for row in _snapshot(factory)["columns"]} == {"nova@x.pt"}


def test_email_de_outra_pessoa_e_recusado(env):
    client, factory, _ = env
    before = _snapshot(factory)
    assert _save(client, values={"email": "u2@x.pt"}).status_code >= 400
    assert _snapshot(factory) == before


def test_telefone_precisa_do_indicativo_e_muda_o_pais(env):
    client, factory, _ = env
    refused = _save(client, values={"telefone": "912345678"})
    assert refused.status_code >= 400 and "indicativo" in refused.json()["detail"]["message"]
    assert _save(client, values={"telefone": "+55 11 99999-9999"}).status_code == 200
    assert {(row[1], row[3]) for row in _snapshot(factory)["columns"]} == {("+5511999999999", "Brasil")}


def test_obrigatorio_vazio_e_opcao_inventada_sao_recusados(env):
    client, factory, _ = env
    before = _snapshot(factory)
    for values in ({"nome": ""}, {"data_nascimento": ""}, {GENERO: "Inventado"}, {OCULTO: "x"}, {FILHO: "x"}):
        assert _save(client, values=values).status_code >= 400, values
    assert _snapshot(factory) == before


def test_sem_filhos_apaga_a_familia_como_no_site(env):
    client, factory, _ = env
    assert _save(client, values={FILHOS: "Não"}).status_code == 200
    fields = _snapshot(factory)["fields"]
    assert fields[STORED_ROWS] == [] and QUANTOS not in fields and fields[OCULTO] == "fica"


# ###################################################################################
# (3) GRUPOS
# ###################################################################################
def test_familia_muda_so_a_linha_enviada(env):
    client, factory, _ = env
    response = _save(client, FAMILIA, groups={RULE: [{"id": "1", "values": {}}, {"id": "2", "values": {IDADE: "2018-03-04"}}]})
    assert response.status_code == 200, response.text
    assert _snapshot(factory)["fields"][STORED_ROWS] == [
        {FILHO: "Marta", IDADE: "2015-02-01"}, {FILHO: "João", IDADE: "2018-03-04"}]


def test_familia_acrescenta_com_o_numero_pedido(env):
    client, factory, _ = env
    assert _save(client, values={QUANTOS: "3"}).status_code == 200
    group = _form(client, FAMILIA)["groups"][0]
    assert group["count"] == 3 and len(group["rows"]) == 2
    rows = [{"id": "1", "values": {}}, {"id": "2", "values": {}}, {"id": "", "values": {FILHO: "Rita"}}]
    assert _save(client, FAMILIA, groups={RULE: rows}).status_code == 200
    assert [row[FILHO] for row in _snapshot(factory)["fields"][STORED_ROWS]] == ["Marta", "João", "Rita"]


def test_familia_recusa_linha_incompleta_desconhecida_ou_a_mais(env):
    client, factory, _ = env
    before = _snapshot(factory)
    for rows in (
        [{"id": "1", "values": {FILHO: ""}}, {"id": "2", "values": {}}],
        [{"id": "9", "values": {}}],
        [{"id": "1", "values": {}}, {"id": "1", "values": {}}],
        [{"id": "", "values": {FILHO: "x"}}] * 11,
    ):
        assert _save(client, FAMILIA, groups={RULE: rows}).status_code >= 400, rows
    assert _save(client, values={QUANTOS: "1"}).status_code >= 400
    assert _snapshot(factory) == before


def test_disponibilidade_grava_e_a_ligacao_mantem_se(env):
    client, factory, _ = env
    before = _snapshot(factory)
    response = _save(client, EQUIPAS, groups={DEPT_RULE: [{"id": "1", "values": {AVAIL: "2 vezes ao mês"}}]})
    assert response.status_code == 200, response.text
    before["teams"][0] = ("2 vezes ao mês", 2, "Colaborador")
    assert _snapshot(factory) == before
    assert _save(client, EQUIPAS, groups={DEPT_RULE: [{"id": "1", "values": {ROLE: "Líder"}}]}).status_code >= 400
    assert _save(client, EQUIPAS, groups={DEPT_RULE: [{"id": "2", "values": {}}]}).status_code >= 400
    assert _snapshot(factory) == before


# ###################################################################################
# (4) PERMISSOES
# ###################################################################################
def test_sem_editar_so_se_ve(env):
    client, factory, state = env
    state["actions"] = {"exibir"}
    before = _snapshot(factory)
    form = _form(client)
    assert form["can_edit"] is False and not any(field["editable"] for field in form["fields"])
    assert _save(client, values={CONJUGE: "x"}).status_code == 403
    assert _snapshot(factory) == before


def test_sem_exibir_nem_sem_sessao_nada_responde(env):
    client, _, state = env
    state["actions"] = set()
    assert client.post(f"{API}/me/form", json={}).status_code == 403
    assert _save(client).status_code == 403
    client.headers.pop("Authorization")
    assert client.post(f"{API}/me/form", json={}).status_code == 401
    assert _save(client).status_code == 401
