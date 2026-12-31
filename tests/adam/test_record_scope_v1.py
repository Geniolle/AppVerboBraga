"""Porque uma pessoa só vê parte dos registos: resposta completa ao administrador, funcional ao líder."""
import json

import pytest

from appgenesis.admin_subprocesses.repositories.auth_profile_repository import AuthorizationProfileAdminRepository
from appgenesis.admin_subprocesses.repositories.functions_repository import FunctionsAdminRepository
from appgenesis.domains.adam import diagnostics, record_scope, service
from appgenesis.domains.adam.catalog import interpret
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services import access_filter as af
from test_scope_v1 import church  # noqa: F401

DEPARTMENT_FIELD = {"key": "dep", "label": "Departamento", "field_type": "list", "list_source_type": "active_departments"}
MENUS = [
    {"key": "membresia", "label": "Colaborador", "config": {"key": "membresia"}},
    {"key": "reporte", "label": "Reporte", "config": {
        "key": "reporte", "menu_config": {"shared_records": True, "additional_fields": [DEPARTMENT_FIELD]}}},
]
ADMIN_SETTINGS = [{
    "key": "administrativo", "label": "Administrativo", "sidebar_section_label": "Sistema",
    "process_additional_fields": [
        {"key": "custom_perfil_de_autorizacao", "label": "Perfil de autorização", "field_type": "header"}],
}]


def _profile(menu, condition, **extra):
    return {"key": "p1", "label": "Contacto (Colaborador)", "status": "ativo", "menu_origin": menu,
            "authorization_level": "v2:exibir", "condicao": condition, **extra}


def _function(**extra):
    return {"key": "f1", "label": "Contacto (Colaborador)", "status": "ativo", "system_profile": "default", "user_ids": [],
            "authorization_profiles": ["p1"], "department_id": "", "department_label": "—",
            "role_id": "r2", "role_label": "Colaborador", **extra}


@pytest.fixture
def setup(church, monkeypatch):  # noqa: F811
    state = {"functions": [_function()], "profiles": [_profile("membresia", "departamento_funcao")],
             "visible": {"membresia", "reporte"}}
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    monkeypatch.setattr(FunctionsAdminRepository, "list_rows", lambda *a, **k: state["functions"])
    monkeypatch.setattr(AuthorizationProfileAdminRepository, "list_rows", lambda *a, **k: state["profiles"])
    monkeypatch.setattr(af, "active_role_values", lambda *a: {
        "r1": ("Líder", "Líder"), "r2": ("Colaborador", "Colaborador")})
    monkeypatch.setattr(diagnostics, "menu_rows", lambda *a: MENUS)
    monkeypatch.setattr(record_scope, "get_sidebar_menu_settings", lambda *a, **k: ADMIN_SETTINGS)
    monkeypatch.setattr(record_scope, "resolve_visible_menu_keys_v1", lambda *a: state["visible"])
    actor_scope = af.record_scope_for_menu_v1
    # O ator (Lia, utilizador 101) vê todos os registos; as outras pessoas passam pelo filtro real.
    monkeypatch.setattr(record_scope, "record_scope_for_menu_v1", lambda session, **k: (
        "todos" if k["user_id"] == 101 else actor_scope(session, **k)))
    for number, department in enumerate(("Crianças", "Crianças", "Louvor"), 1):
        church.db.add(ProcessRecord(id=number, entity_id=10, menu_key="reporte", section_key="aba", state="ativo",
                                    record_id=f"r{number}", values_json=json.dumps({"dep": department}),
                                    created_by_user_id=102 if number == 1 else 103))
    church.db.commit()

    def ask(user="#2", menu="membresia", admin=True):
        return diagnostics.diagnose(church.db, church.person(10, 1, admin=admin), "authorization.scope",
                                    {"user": user, "menu": menu})
    ask.state, ask.church = state, church
    return ask


def _steps(response):
    return {step["label"]: step["text"] for step in response["steps"]["items"]}


def test_admin_gets_the_functional_and_the_technical_answer(setup):
    response = setup()
    assert response["state"] == "VALIDADO"
    assert response["message"] == (
        "Ana Dentro (#2) só vê em Colaborador os registos do departamento Crianças, porque o acesso está limitado aos "
        "departamentos onde tem vínculo ativo. É a configuração atual: em Sistema › Administrativo › Perfil de autorização, "
        "o perfil Contacto (Colaborador) tem o campo Condição com o valor «Registos do departamento da função».")
    assert response["steps"]["title"] == "O motivo, passo a passo (produção, entidade 1001)"
    assert _steps(response) == {
        "Vínculos ativos": "Crianças (Colaborador).",
        "Função": "Contacto (Colaborador), automática pelo cargo Colaborador.",
        "Perfil": "Contacto (Colaborador).",
        "Condição": "Registos do departamento da função.",
        "Ações neste menu": "Exibir.",
        "Resultado": "vê 2 de 4 registos.",
    }


def test_leader_gets_only_the_functional_part(setup):
    response = setup(admin=False)
    assert response["message"].endswith("fale com um administrador da entidade.")
    assert "steps" not in response
    for hidden in ("Condição", "Perfil", "Administrativo", "Contacto (Colaborador)", "Crianças"):
        assert hidden not in str(response)


def test_leader_cannot_ask_about_people_outside_the_led_teams(setup):
    assert setup(user="#4", admin=False) == setup(user="#999", admin=False)


@pytest.mark.parametrize("condition, text, count", [
    ("todos_registos", "vê todos os registos de Reporte", "vê 3 de 3 registos."),
    ("registo_utilizador", "só vê em Reporte os registos que criou", "vê 1 de 3 registos."),
    ("departamento_funcao", "os registos do departamento Crianças", "vê 2 de 3 registos."),
])
def test_each_condition_of_a_common_process(setup, condition, text, count):
    setup.state["profiles"] = [_profile("reporte", condition)]
    response = setup(menu="reporte")
    assert text in response["message"]
    assert _steps(response)["Resultado"] == count


def test_widest_condition_wins_and_names_only_its_profile(setup):
    setup.state["profiles"] = [_profile("reporte", "departamento_funcao"),
                               _profile("reporte", "todos_registos", key="p2", label="Perfil largo")]
    setup.state["functions"] = [_function(), _function(key="f2", label="Função larga", user_ids=[102],
                                                       authorization_profiles=["p2"])]
    response = setup(menu="reporte")
    assert "o perfil Perfil largo tem" in response["message"]
    assert _steps(response)["Função"] == "Função larga, atribuída à pessoa."


def test_no_matching_link_no_menu_and_inactive_person(setup):
    setup.state["functions"] = [_function(role_id="r1", role_label="Líder", user_ids=[102])]
    assert "não vê nenhum registo" in setup()["message"]
    setup.state["visible"] = set()
    assert setup()["state"] == "SEM_PERMISSAO"
    church_ = setup.church
    member = church_.db.get(diagnostics.EntityMember, (10, 2))
    member.profile_custom_fields = {diagnostics.STATE_STORAGE_KEY: "inativo"}
    church_.db.commit()
    assert setup()["state"] == "CONFIGURACAO_INCOMPLETA"


def test_inherited_profile_says_where_it_is_managed(setup):
    setup.state["profiles"] = [_profile("membresia", "departamento_funcao", inherited=True)]
    assert "entidade Owner" in setup()["message"]


def test_no_count_when_the_admin_does_not_see_every_record(setup, monkeypatch):
    monkeypatch.setattr(record_scope, "record_scope_for_menu_v1", af.record_scope_for_menu_v1)
    assert "Resultado" not in _steps(setup())


@pytest.mark.parametrize("message", [
    "Adam, por que a colaboradora 2 ela só consegue ver os contatos do departamento dela?",
    "Porque é que a Ana Dentro só vê alguns contactos?",
    "O colaborador 2 não consegue ver todos os contactos",
])
def test_real_question_reaches_the_answer(setup, monkeypatch, message):
    """A frase do utilizador, com o ID, "contatos" e o menu com outro nome na entidade."""
    monkeypatch.setattr(service, "can_use", lambda *a: True)
    monkeypatch.setattr(service, "permitted", lambda *a: True)
    monkeypatch.setattr(service, "describe", lambda *a: [])
    church_ = setup.church
    key, params, response, _ = service._understand(
        church_.db, church_.person(10, 1, admin=True), message, {}, None)
    assert (key, params, response) == ("authorization.scope", {"menu": "membresia", "user": "#2"}, None)


def test_old_access_questions_keep_their_answer():
    assert interpret("a Ana não consegue ver o menu Agenda")[0].key == "authorization.diagnose"
    assert interpret("não consigo ver o menu Agenda")[0].key == "menu.check_visibility"


def test_menu_with_its_own_rule_explains_it_and_has_no_total(setup, monkeypatch):
    monkeypatch.setattr(diagnostics, "menu_rows", lambda *a: [
        {"key": "equipa", "label": "Equipa", "config": {"key": "equipa", "menu_config": {"shared_records": True}}}])
    setup.state.update(profiles=[_profile("equipa", "todos_registos")], visible={"equipa"})
    response = setup(menu="equipa")
    assert "mostra só as pessoas dos departamentos que cada um lidera" in response["message"]
    assert "Resultado" not in _steps(response)


@pytest.mark.parametrize("message", [
    "Qual o motivo da colaboradora Ana Dentro não ter acesso a mais de 23 colaboradores?",
    "Porque é que a Ana Dentro não tem acesso a todos os contactos?",
    "Qual o motivo da Ana Dentro só ver 23 colaboradores?",
    "Porque é que a Ana Dentro só vê os colaboradores do departamento dela?",
    "Quantos colaboradores consegue a Ana Dentro ver?",
    "Olá Adam, porque é que a Ana Dentro só tem acesso a algumas pessoas?",
])
def test_other_ways_to_ask_reach_the_same_answer(setup, message):
    ctx = setup.church.person(10, 1, admin=True)
    key, params, response, _ = service._understand(setup.church.db, ctx, message, {}, None)
    assert response is None and key == "authorization.scope"
    assert params == {"user": "#2", "menu": "membresia"}


def test_people_words_never_replace_a_named_menu(setup):
    ctx = setup.church.person(10, 1, admin=True)
    key, params, _, _ = service._understand(
        setup.church.db, ctx, "Porque é que a Ana Dentro só vê 3 pessoas no Reporte?", {}, None)
    assert key == "authorization.scope" and params == {"user": "#2", "menu": "reporte"}


def test_access_to_a_menu_is_not_a_question_about_its_records():
    for message in ("A Ana não tem acesso à Agenda", "A Ana não tem mais acesso à Agenda", "A Ana ficou sem acesso à Agenda"):
        assert interpret(message)[0].key == "authorization.diagnose", message
    assert interpret("A Ana não vê mais a Agenda")[0] is None
    assert interpret("Quantos colaboradores tem o Louvor?")[0].key == "collaborator.count"


@pytest.mark.parametrize("invisible", ["\u00ad", "\u200b", "\u200d", "\ufeff"])
def test_an_invisible_character_in_the_stored_name_is_ignored(setup, monkeypatch, invisible):
    people = [(2, f"Patrí{invisible}cia Lopes", "ativo"), (3, "Patrícia Fenner", "ativo"), (4, "Daniela Lopes", "ativo")]
    monkeypatch.setattr(diagnostics, "collaborators", lambda *a: people)
    ctx = setup.church.person(10, 1, admin=True)
    message = "Qual o motivo da colaboradora Patrícia Lopes não ter acesso a mais de 23 colaboradores?"
    key, params, response, _ = service._understand(setup.church.db, ctx, message, {}, None)
    assert response is None and key == "authorization.scope"
    assert params == {"user": "#2", "menu": "membresia"}
