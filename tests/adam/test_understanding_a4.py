"""A4: o Adam percebe conversa, recusas, dúvidas e o assunto anterior, e diz quando não sabe fazer."""
import numpy as np
import pytest

from appgenesis.domains.adam import dialogue, names, service, similarity, understanding
from appgenesis.domains.adam.catalog import CAPABILITIES, interpret, normalize
import test_conversation_a1
import test_scope_v1

church = test_scope_v1.church
talk = test_conversation_a1.talk


@pytest.fixture
def no_writes(monkeypatch):
    monkeypatch.setattr(service, "prepare", lambda *a: pytest.fail("não pode preparar uma alteração"))


# ###################################################################################
# (1) RECUSAS E PERGUNTAS SOBRE EFEITOS NUNCA PREPARAM UMA ALTERAÇÃO
# ###################################################################################


@pytest.mark.parametrize("message", [
    "Não quero eliminar o departamento Louvor", "Não apagues o departamento Louvor", "Não elimines o departamento Louvor",
    "Já não preciso de inativar o departamento Louvor", "Não vou criar um departamento", "Não inative o departamento Louvor",
])
def test_a_refusal_changes_nothing(talk, no_writes, message):
    out = talk(talk.admin, message)
    assert out["state"] == "CANCELADO" and "capabilities" not in out


@pytest.mark.parametrize("message", [
    "O que acontece se eu inativar o departamento Louvor?", "Eliminar o departamento Louvor apaga as pessoas?",
    "Se eu eliminar o departamento Louvor perco os dados?", "Quem criou o departamento Louvor?",
])
def test_a_question_about_the_effect_is_not_a_request(talk, no_writes, message):
    out = talk(talk.admin, message)
    assert out["message"].startswith("Ainda não sei dizer") and "confirmation" not in out


def test_the_effect_question_offers_only_allowed_actions(talk):
    assert talk(talk.leader, "O que acontece se eu inativar o departamento Crianças?")["capabilities"] == []


def test_a_correction_keeps_the_part_that_is_wanted(talk):
    out = talk(talk.admin, "Não quero eliminar o departamento Louvor, quero inativar o departamento Louvor")
    assert out["state"] == "AGUARDANDO_CONFIRMACAO"


@pytest.mark.parametrize("message,key", [
    ("Podes eliminar o departamento Louvor?", "department.delete"), ("Quero inativar o departamento Louvor", "department.set_status"),
    ("Se puder criar um departamento, agradeço", "department.create"), ("Não consigo criar um reporte", "menu.check_visibility"),
])
def test_requests_are_still_requests(message, key):
    assert understanding.without_refusals(message) is None and not understanding.asks_about_effect(message)
    assert interpret(message)[0].key == key


def test_no_example_of_the_catalog_is_read_as_refusal_or_talk():
    for phrase in [phrase for item in CAPABILITIES for phrase in item.phrases]:
        assert understanding.small_talk(phrase) is None, phrase
        assert understanding.without_refusals(phrase) is None, phrase
        assert not understanding.asks_about_effect(phrase), phrase


# ###################################################################################
# (2) A MEIO DE UM PEDIDO, NEM TUDO É UM DADO
# ###################################################################################


@pytest.mark.parametrize("message", ["não, esquece isso", "deixa estar", "mudei de ideias", "já não quero", "obrigado"])
def test_giving_up_never_becomes_the_name(talk, message):
    talk(talk.admin, "Quero criar um departamento")
    out = talk(talk.admin, message)
    assert "fields" not in out and dialogue.get(10, talk.admin.user_id) is None


def test_a_doubt_keeps_the_request_without_filling_it(talk):
    talk(talk.admin, "Quero criar um departamento")
    out = talk(talk.admin, "para que serve isso")
    assert "«Criar departamento»" in out["message"] and out["fields"] == ["name", "description"]
    assert talk(talk.admin, "Teatro")["fields"] == ["description"]


def test_not_knowing_shows_only_the_visible_names(talk):
    talk(talk.leader, "Não consigo ver")
    out = talk(talk.leader, "não sei")
    assert out["options"] == ["Reporte Infantil", "Agenda"] and out["option_field"] == "menu"
    assert talk(talk.leader, "a Agenda")["message"].startswith("Em Agenda pode")


def test_general_help_moves_to_the_process(talk):
    assert talk(talk.leader, "Como funciona?")["fields"] == ["topic"]
    talk(talk.leader, "O reporte")
    assert dialogue.recall(10, talk.leader.user_id).capability == "process.guide"


# ###################################################################################
# (3) O ASSUNTO ANTERIOR
# ###################################################################################


def test_follow_up_uses_the_previous_subject(talk):
    talk(talk.admin, "Quem é o líder do Louvor?")
    assert talk(talk.admin, "E das Crianças?")["message"] == "Líder de Crianças: Lia Líder."
    assert talk(talk.admin, "E quantas pessoas tem?")["message"] == "Crianças tem 2 pessoas."
    assert talk(talk.admin, "Quem são?")["message"] == "Crianças tem 2 pessoas."
    talk(talk.leader, "O que posso fazer na Agenda?")
    assert talk(talk.leader, "E no Reporte Infantil?")["message"].startswith("Em Reporte Infantil pode")


def test_a_new_name_is_never_replaced_by_the_previous_one(talk):
    talk(talk.admin, "Porque é que a Ana Dentro não consegue ver a Agenda?")
    assert talk(talk.admin, "Porque é que o Xavier não consegue ver a Agenda?")["fields"] == ["user"]
    talk(talk.admin, "Quantas pessoas tem o Louvor?")
    assert talk(talk.admin, "Quantos colaboradores temos?")["message"] == "A entidade tem 4 colaboradores."


def test_a_write_never_inherits_a_name(talk, no_writes):
    talk(talk.admin, "Quem é o líder do Louvor?")
    assert talk(talk.admin, "Eliminar departamento")["fields"] == ["department"]


def test_the_subject_stays_with_the_person_and_ends_with_the_conversation(talk):
    talk(talk.admin, "Quem é o líder do Louvor?")
    assert dialogue.recall(10, talk.leader.user_id) is None and dialogue.recall(20, talk.admin.user_id) is None
    # É o que o botão «Nova conversa» envia.
    assert talk(talk.admin, "cancelar")["state"] == "CANCELADO"
    assert dialogue.recall(10, talk.admin.user_id) is None


def test_the_subject_expires():
    now = {"t": 0.0}
    dialogue.remember(7, 7, "department.leader", {"department": "Louvor"}, lambda: now["t"])
    assert dialogue.recall(7, 7, lambda: now["t"]).params == {"department": "Louvor"}
    now["t"] = dialogue.TTL_SECONDS
    assert dialogue.recall(7, 7, lambda: now["t"]) is None
    dialogue.clear(7, 7)


def test_an_inherited_name_is_checked_again(talk):
    """O assunto guardado não dá acesso: a consulta volta a passar pelo alcance de quem pergunta."""
    dialogue.remember(10, talk.leader.user_id, "department.leader", {"department": "Louvor"})
    assert "Fora" not in str(talk(talk.leader, "Quem são?"))


# ###################################################################################
# (4) CONVERSA, ERROS DE ESCRITA E LIMITES
# ###################################################################################


@pytest.mark.parametrize("message", ["Olá", "Bom dia Adam, tudo bem?", "Quem és tu?", "O que sabes fazer?", "Não percebi",
                                     "Obrigado!", "Muito obrigada pela ajuda", "Até amanhã", "???"])
def test_small_talk_gets_an_answer_and_no_action(talk, message):
    out = talk(talk.leader, message)
    assert out["state"] == "CONVERSA" and "capabilities" not in out and "fields" not in out


def test_abilities_follow_the_permissions(talk):
    assert "mostrar a sua equipa" in talk(talk.leader, "O que sabes fazer?")["message"]
    assert "mostrar a sua equipa" not in talk(talk.member, "O que sabes fazer?")["message"]


def test_misspelt_name_asks_and_a_write_ignores_it(talk, church):
    out = talk(talk.leader, "Como funciona a Ajenda?")
    assert out["options"] == ["Agenda"] and out["option_field"] == "menu"
    capability = service.REGISTRY["department.delete"]
    assert names.fill(church.db, talk.admin, capability, "Eliminar o departamento Louvro", {}) == ({}, {})
    assert "Fora" not in str(talk(talk.leader, "Quem é o líder do Luovor?"))


@pytest.fixture
def ranked(monkeypatch):
    """Substitui a semelhança por valores fixos."""
    monkeypatch.setattr(similarity, "ready", lambda: True)
    return lambda *pairs: monkeypatch.setattr(similarity, "rank", lambda text, allowed: list(pairs))


def test_says_so_when_it_cannot_do_it(talk, ranked):
    ranked((similarity.OUTSIDE, .90), ("team.list", .88))
    for message in ("Conta-me uma anedota", "Como posso fazer um bolo?"):
        out = talk(talk.leader, message)
        assert out["message"].startswith("Isso ainda não sei fazer.") and "capabilities" not in out and "fields" not in out
    ranked((similarity.OUTSIDE, .90), ("team.list", .899))
    assert talk(talk.leader, "Conta-me uma anedota")["suggested"] is True


def test_answers_at_once_only_a_sure_query(talk, ranked, no_writes):
    ranked(("team.list", .96), ("department.leader", .90))
    out = talk(talk.leader, "Gente comigo")
    assert out["message"] == "Percebi «Consultar a minha equipa». A sua equipa tem 2 pessoas."
    for pairs in ((("team.list", .92), ("department.leader", .80)), (("team.list", .96), ("department.leader", .95)),
                  (("department.leader", .97), ("team.list", .80))):   # fraca, empatada ou sem o departamento
        ranked(*pairs)
        assert talk(talk.leader, "Gente comigo")["suggested"] is True
    ranked(("department.delete", .99), ("team.list", .80))
    assert talk(talk.admin, "Fora com o departamento Louvor")["suggested"] is True


def test_outside_examples_are_compared_but_never_suggested(monkeypatch):
    monkeypatch.setattr(similarity, "_index", (lambda text: np.array([1.0, 0.0]), [
        (np.array([.9, 0]), similarity.OUTSIDE), (np.array([.899, 0]), "team.list"), (np.array([1, 0]), "role.list")]))
    assert similarity.suggest("x", {"team.list"}) == ["team.list"]
    phrases = [phrase for phrase, _ in similarity.outside_examples()]
    assert len(phrases) == len(set(phrases)) and all(phrase == normalize(phrase) for phrase in phrases)
    assert not set(phrases) & {phrase for phrase, _ in similarity.examples()}


@pytest.mark.parametrize("message", [
    "Olá Adam, pode me ajudar?", "Bom dia! Podes ajudar-me?", "Adam, em que você pode me ajudar?", "Oi, o que você faz?"])
def test_a_greeting_does_not_hide_the_question(message):
    assert understanding.small_talk(message) == "quem"


def test_only_the_greeting_is_removed():
    assert understanding.without_greeting("Olá Adam, quem lidera o Louvor?") == "quem lidera o Louvor?"
    assert understanding.without_greeting("Adam Silva não vê a Agenda") == "Adam Silva não vê a Agenda"
    assert understanding.without_greeting("Olá Adam!") == "Olá Adam!"
    assert understanding.small_talk("Olá Adam!") == "cumprimento"
