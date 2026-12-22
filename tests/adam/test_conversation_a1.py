"""A1: o Adam lê os nomes na frase e responde sobre equipas, sempre no alcance de quem pergunta."""
import pytest
from fastapi import HTTPException

from appgenesis.domains.adam import context, diagnostics, execution, names, service
from appgenesis.domains.adam.catalog import REGISTRY
import test_scope_v1

church = test_scope_v1.church

MENUS = [{"key": "reporte", "label": "Reporte Infantil", "config": {}}, {"key": "agenda", "label": "Agenda", "config": {}}]


@pytest.fixture
def talk(church, monkeypatch):
    """Conversa por frases, sem substituir pessoas, departamentos nem alcance."""
    monkeypatch.setattr(context, "can_act_on_menu_v1", lambda session, **k: k["menu_key"] != "sessoes" or k["user_id"] == 103)
    monkeypatch.setattr(context, "hidden_tab_keys_v1", lambda *a, **k: frozenset())
    monkeypatch.setattr(execution, "transport_enabled", lambda: False)
    monkeypatch.setattr(diagnostics, "menu_rows", lambda session, ctx: [m for m in MENUS if m["key"] in ctx.visible])
    monkeypatch.setattr(diagnostics, "can_act_on_menu_v1", lambda session, **k: k["action"] != "eliminar")
    monkeypatch.setattr(diagnostics, "hidden_tab_keys_v1", lambda *a, **k: frozenset())
    monkeypatch.setattr(diagnostics, "resolve_visible_menu_keys_v1", lambda *a: {"reporte", "agenda"})
    monkeypatch.setattr(diagnostics, "resolve_menu_actions_v1", lambda *a, **k: frozenset({"exibir"}))
    monkeypatch.setattr(diagnostics, "profiles", lambda *a: [])

    def say(ctx, message, capability=None, params=None):
        return service.converse(church.db, ctx, message, capability, params or {})

    say.leader = church.person(10, 1)
    say.admin = church.person(10, 3, admin=True)
    say.member = church.person(10, 2)
    say.other = church.person(20, 1)
    for ctx in (say.leader, say.admin, say.member, say.other):
        ctx.visible.add("agenda")
    return say


def test_leader_questions_answer_without_a_form(talk):
    ask = lambda text: talk(talk.leader, text)  # noqa: E731
    team = ask("Quais são as pessoas da minha equipa?")
    assert team["message"] == "A sua equipa tem 2 pessoas."
    assert team["evidence"] == [{"department": "Crianças", "people": ["Ana Dentro — Colaborador", "Lia Líder — Líder"]}]
    assert ask("Quem é o líder das Crianças?")["message"] == "Líder de Crianças: Lia Líder."
    assert ask("Quem está no departamento Crianças?")["message"] == "Crianças tem 2 pessoas."
    assert ask("Quantos colaboradores temos?")["message"] == "Os departamentos que lidera têm 2 colaboradores."
    can = ask("O que é que eu posso fazer no Reporte Infantil?")
    assert can["message"] == "Em Reporte Infantil pode exibir, criar, editar. Não pode eliminar."
    assert ask("Não consigo eliminar um reporte, porquê?")["message"] == can["message"]
    denied = ask("Porque é que a Ana não consegue eliminar um reporte?")
    assert denied["evidence"][0]["user"] == "Ana Dentro (#2)"
    assert denied["state"] == "SEM_PERMISSAO"


def test_admin_counts_only_the_active_entity(talk):
    assert talk(talk.admin, "Quantos colaboradores temos?")["message"] == "A entidade tem 4 colaboradores."
    assert talk(talk.admin, "Quantas pessoas tem o departamento Louvor?")["message"] == "Louvor tem 2 pessoas."


@pytest.mark.parametrize("message", [
    "Quem é o líder do Louvor?", "Quem está no departamento Louvor?", "Quantas pessoas tem o departamento Louvor?",
    "Porque é que o Rui não consegue ver a Agenda?", "Porque é que a Zita não consegue ver a Agenda?",
    "Porque é que o #4 não consegue ver a Agenda?",
])
def test_leader_never_reaches_other_teams_or_entities(talk, message):
    text = str(talk(talk.leader, message))
    assert not any(name in text for name in ("Fora", "Alheia", "Rui", "Zita"))


def test_same_department_name_answers_with_the_active_entity(talk):
    assert talk(talk.other, "Quem é o líder das Crianças?")["message"] == "Líder de Crianças: Ana Dentro."
    assert "Zita Alheia" in str(talk(talk.other, "Quais são as pessoas da minha equipa?"))


def test_who_leads_nothing_has_no_team_queries(talk):
    for message in ("Quais são as pessoas da minha equipa?", "Quem é o líder das Crianças?", "Quantos colaboradores temos?"):
        assert talk(talk.member, message)["state"] == "SEM_PERMISSAO"
    with pytest.raises(HTTPException):
        talk(talk.member, "", "team.list")


def test_ambiguous_name_asks_and_continues_with_the_answer(talk):
    first = talk(talk.admin, "Porque é que a Ana não consegue ver a Agenda?")
    assert first["options"] == ["Ana Dentro (#2)", "Ana Fora (#3)"] and first["option_field"] == "user"
    assert talk(talk.admin, "A 3")["evidence"][0]["user"] == "Ana Fora (#3)"
    talk(talk.admin, "Porque é que a Ana não consegue ver a Agenda?")
    clicked = talk(talk.admin, "Ana Dentro (#2)", first["capability"], {"user": "Ana Dentro (#2)"})
    assert clicked["evidence"][0]["user"] == "Ana Dentro (#2)"


def test_unknown_reference_keeps_the_rest_of_the_request(talk):
    missing = talk(talk.admin, "Porque é que o Xavier não consegue ver a Agenda?")
    assert missing["fields"] == ["user"]
    unknown = talk(talk.admin, "Xavier")
    assert unknown["state"] == "REFERENCIA_INVALIDA" and unknown["fields"] == ["user"]
    assert talk(talk.admin, "Rui Fora")["evidence"][-1]["menu"] == "Agenda"


def _fill(church, ctx, key, message):
    return names.fill(church.db, ctx, REGISTRY[key], message, {})


def test_write_needs_the_full_name_or_the_id(talk, church, monkeypatch):
    monkeypatch.setattr(names, "active_role_values", lambda *a: {"1": ("Líder", "Líder"), "2": ("Colaborador", "Colaborador")})
    key = "user.assign_department"
    params, choices = _fill(church, talk.admin, key, "Vincula o Rui ao departamento Crianças")
    assert params == {"department": "Crianças"} and choices == {"user": ["Rui Fora (#4)"]}
    params, choices = _fill(church, talk.admin, key, "Vincula o Rui Fora ao departamento Crianças como líder")
    assert params == {"department": "Crianças", "role": "Líder", "user": "#4"} and not choices
    assert _fill(church, talk.admin, key, "Vincula o #4 ao departamento Crianças")[0]["user"] == "#4"
    params, choices = _fill(church, talk.admin, "department.delete", "Elimina o departamento Criança")
    assert params == {} and choices == {"department": ["Crianças"]}


def test_names_match_whole_words_only(talk, church):
    params, choices = _fill(church, talk.admin, "user.diagnose", "Verificar utilizador desta semana")
    assert params == {} and choices == {}
    assert talk(talk.admin, "Desativar o departamento Louvor", None)["state"] == "AGUARDANDO_CONFIRMACAO"


def test_unrelated_question_leaves_the_pending_request(talk):
    talk(talk.admin, "Porque é que o Xavier não consegue ver a Agenda?")
    talk(talk.admin, "Xavier")
    out = talk(talk.admin, "Vai chover amanhã de manhã em Braga?")
    assert out["message"] == "Escolha uma capacidade disponível." and out["capabilities"]
    assert service.dialogue.get(10, talk.admin.user_id) is None
    # Campo de texto livre: uma pergunta nunca passa a ser o nome do departamento.
    talk(talk.admin, "Criar departamento")
    assert talk(talk.admin, "Está tudo bem?")["message"] == "Escolha uma capacidade disponível."
    assert service.dialogue.get(10, talk.admin.user_id) is None
    talk(talk.admin, "Criar departamento")
    assert talk(talk.admin, "Teatro e Artes do Ministério Jovem")["fields"] == ["description"]


def test_count_never_ignores_a_department_it_does_not_know(talk):
    for ctx, name in ((talk.admin, "Teatro"), (talk.leader, "Louvor")):
        out = talk(ctx, f"Quantas pessoas tem o departamento {name}?")
        assert out["fields"] == ["department"] and "colaboradores" not in out["message"]
    assert talk(talk.leader, "Crianças")["message"] == "Crianças tem 2 pessoas."


def test_write_does_not_take_a_known_name_inside_another(talk, church):
    delete = "department.delete"
    for message in ("Apaga o departamento Louvor Jovem", "Apaga o departamento Novo Louvor"):
        assert _fill(church, talk.admin, delete, message) == ({}, {"department": ["Louvor"]})
    params, choices = _fill(church, talk.admin, delete, "Apaga o departamento Louvor e Crianças")
    assert params == {} and sorted(choices["department"]) == ["Crianças", "Louvor"]
    assert _fill(church, talk.admin, delete, "Apaga o departamento Louvor por favor")[0] == {"department": "Louvor"}


# Nome parecido, mas não o que foi pedido: nunca se responde por outro menu ou outra pessoa.
NOT_FOUND = "Não encontrei exatamente esse nome. Escolha a opção ou escreva outro nome."


@pytest.mark.parametrize("message", [
    "O que é que eu posso fazer no Reporte Financeiro?", "Não consigo ver o Reporte Financeiro",
])
def test_similar_menu_name_is_offered_and_never_assumed(talk, message):
    out = talk(talk.leader, message)
    assert out["message"] == NOT_FOUND and out["options"] == ["Reporte Infantil"] and out["option_field"] == "menu"
    assert not out["evidence"]
    clicked = talk(talk.leader, "Reporte Infantil", out["capability"], {"menu": "Reporte Infantil"})
    assert clicked["message"].startswith("Em Reporte Infantil pode")


def test_menu_out_of_reach_answers_like_an_unknown_name(talk):
    answers = [talk(talk.leader, f"O que é que eu posso fazer no Reporte {name}?") for name in ("Financeiro", "Inexistente")]
    assert answers[0] == answers[1]


def test_similar_person_name_is_offered_and_never_assumed(talk):
    out = talk(talk.leader, "Porque é que a Ana Silva não consegue ver a Agenda?")
    assert out["message"] == NOT_FOUND and out["options"] == ["Ana Dentro (#2)"] and out["option_field"] == "user"


@pytest.mark.parametrize("message", [
    "Não consigo eliminar um reporte hoje", "Não consigo criar reportes, porquê?", "Não consigo ver o menu reporte por favor",
])
def test_common_words_around_a_partial_name_do_not_ask(talk, message):
    assert talk(talk.leader, message)["message"].startswith("Em Reporte Infantil pode")
