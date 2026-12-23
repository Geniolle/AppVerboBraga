"""A5: duas perguntas na mesma frase, erros de escrita e pedidos fora do âmbito."""
import pytest

from appgenesis.domains.adam import dialogue, service, similarity, understanding
from appgenesis.domains.adam.catalog import CAPABILITIES, interpret
import test_conversation_a1
import test_scope_v1

church = test_scope_v1.church
talk = test_conversation_a1.talk


@pytest.fixture
def no_writes(monkeypatch):
    monkeypatch.setattr(service, "prepare", lambda *a: pytest.fail("não pode preparar uma alteração"))


@pytest.fixture
def ranked(monkeypatch):
    """Substitui a semelhança por valores fixos."""
    monkeypatch.setattr(similarity, "ready", lambda: True)
    return lambda *pairs: monkeypatch.setattr(similarity, "rank", lambda text, allowed: list(pairs))


# ###################################################################################
# (1) DUAS PERGUNTAS NA MESMA FRASE
# ###################################################################################


def test_two_questions_get_two_answers(talk):
    out = talk(talk.leader, "Quem é o líder das Crianças e quantas pessoas tem?")
    assert out["message"] == "Líder de Crianças: Lia Líder."
    assert [item["message"] for item in out["more"]] == ["Crianças tem 2 pessoas."]


def test_how_many_after_a_department(talk):
    out = talk(talk.admin, "Quem lidera o Louvor e quantos são?")
    assert out["more"][0]["message"] == "Louvor tem 2 pessoas."
    assert talk(talk.admin, "Quem são?")["message"] == "Louvor tem 2 pessoas."


def test_the_same_question_about_two_names(talk):
    out = talk(talk.leader, "O que posso fazer na Agenda e no Reporte Infantil?")
    assert out["message"].startswith("Em Agenda pode") and out["more"][0]["message"].startswith("Em Reporte Infantil pode")
    out = talk(talk.admin, "Quem é o líder do Louvor e das Crianças?")
    assert "Louvor" in out["message"] and "Crianças" in out["more"][0]["message"]


@pytest.mark.parametrize("message", ["Quem são os líderes e as pessoas da minha equipa?", "Como faço para criar e guardar um reporte?",
                                     "Quem é o líder das Crianças?"])
def test_one_question_gets_one_answer(talk, message):
    assert "more" not in talk(talk.leader, message)


@pytest.mark.parametrize("message", ["Quem é o líder do Louvor e elimina o departamento Louvor",
                                     "Quantas pessoas temos e cria um departamento", "Inativa o departamento Louvor e quem é o líder das Crianças?"])
def test_a_write_is_never_half_of_a_double_answer(talk, no_writes, message):
    assert "more" not in talk(talk.admin, message)


def test_the_second_answer_respects_the_scope(talk):
    out = talk(talk.leader, "Quem é o líder das Crianças e quem é o líder do Louvor?")
    assert "Fora" not in str(out)


def test_a_name_with_and_is_not_split(talk, monkeypatch):
    monkeypatch.setattr(service.names, "has_joined_name", lambda *a: True)
    assert "more" not in talk(talk.leader, "O que posso fazer na Agenda e no Reporte Infantil?")


# ###################################################################################
# (2) ERROS DE ESCRITA
# ###################################################################################


@pytest.mark.parametrize("message,key", [
    ("quem é o lidr das Crianças", "department.leader"), ("kem lidera as Crianças", "department.leader"),
    ("como funsiona o Reporte Infantil", "process.guide"), ("quantas pesoas temos", "collaborator.count"),
])
def test_a_misspelt_query_is_answered_and_says_what_was_understood(talk, message, key):
    out = talk(talk.leader, message)
    assert out["message"].startswith("Percebi «")
    assert dialogue.recall(10, talk.leader.user_id).capability == key


@pytest.mark.parametrize("message", ["elimna o departamento Louvor", "nao quero eliminr o departamento Louvor", "inatvar o departamento Louvor"])
def test_a_misspelt_write_is_never_guessed(talk, no_writes, message):
    out = talk(talk.admin, message)
    assert "confirmation" not in out and "fields" not in out


def test_a_misspelt_answer_is_still_the_answer(talk):
    talk(talk.admin, "Quero criar um departamento")
    assert talk(talk.admin, "Lidr")["fields"] == ["description"]
    assert dialogue.get(10, talk.admin.user_id).params["name"] == "Lidr"


def test_names_and_known_words_are_kept():
    assert understanding.spelled("Quem anda no Louvor?") == "Quem anda no Louvor?"
    assert understanding.spelled("Quem lidera o Lidro?", {"lidro"}) == "Quem lidera o Lidro?"
    for phrase in [phrase for item in CAPABILITIES for phrase in item.phrases]:
        assert understanding.spelled(phrase) == phrase
    for phrase, _ in similarity.outside_examples():
        assert understanding.spelled(phrase) == phrase


# ###################################################################################
# (3) FORA DO ÂMBITO E CONVERSA
# ###################################################################################


def test_a_count_of_something_else_is_not_the_team(talk, ranked):
    ranked((similarity.OUTSIDE, .95), ("collaborator.count", .90))
    assert interpret("Quantas pessoas foram ao culto?")[0].key == "collaborator.count"
    assert talk(talk.leader, "Quantas pessoas foram ao culto?")["message"].startswith("Isso ainda não sei fazer.")
    assert "colaboradores" in talk(talk.leader, "Quantas pessoas temos?")["message"]


@pytest.mark.parametrize("message", ["obrigado", "adeus"])
def test_only_an_unfinished_write_is_mentioned(talk, message):
    talk(talk.leader, "Não consigo ver")
    assert "por terminar" not in talk(talk.leader, message)["message"]
    assert dialogue.get(10, talk.leader.user_id) is None
    talk(talk.admin, "Quero criar um departamento")
    assert "«Criar departamento» ficou por terminar" in talk(talk.admin, message)["message"]


@pytest.mark.parametrize("message", ["És uma pessoa ou um robô?", "Em que me podes ser útil?"])
def test_who_are_you_in_other_words(talk, message):
    assert talk(talk.leader, message)["state"] == "CONVERSA"
