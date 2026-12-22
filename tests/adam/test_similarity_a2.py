"""A2: a IA de semelhança só sugere, no alcance de quem pergunta, e pode falhar sem parar o Adam.

O modelo é substituído por um codificador simples: aqui não se testa o acerto, só as regras.
"""
import json
import threading
from pathlib import Path

import numpy as np
import pytest

from appgenesis.domains.adam import catalog, diagnostics, names, service, similarity
from appgenesis.domains.adam.catalog import REGISTRY
import test_conversation_a1
import test_scope_v1

church = test_scope_v1.church
talk = test_conversation_a1.talk
REMOVE = "Tira a Ana Dentro das Crianças"


@pytest.fixture
def model(monkeypatch):
    """Codificador por palavras; regista o texto que chega à IA."""
    seen, vocabulary = [], {}

    def encode(text):
        seen.append(text)
        vector = np.zeros(4000)
        for word in text.split():
            vector[vocabulary.setdefault(word, len(vocabulary))] = 1
        return vector / (np.linalg.norm(vector) or 1)

    monkeypatch.setattr(similarity, "_index", None)
    monkeypatch.setattr(similarity, "examples", lambda: [
        ("tira colaborador departamento", "user.remove_department"),
        ("poe colaborador departamento", "user.assign_department"),
        ("tira departamento", "department.delete"),
        ("tira colaborador menu", "authorization.diagnose"),
        ("tira equipa", "team.list")])
    similarity.load(encode)
    seen.clear()
    return seen


def _keys(response):
    return [item["key"] for item in response["capabilities"]]


def test_suggests_at_most_three_and_never_runs(talk, model, church, monkeypatch):
    monkeypatch.setattr(service, "prepare", lambda *a: pytest.fail("não pode preparar"))
    monkeypatch.setattr(service, "diagnose", lambda *a: pytest.fail("não pode consultar"))
    response = talk(talk.admin, REMOVE)
    assert response["suggested"] is True and response["state"] == "INCONCLUSIVO"
    assert _keys(response)[0] == "user.remove_department" and len(_keys(response)) == 3
    assert "confirmation" not in response
    assert model == ["tira a colaborador das departamento"]


def test_suggestions_stay_inside_the_permissions(talk, model, church):
    allowed = {item["key"] for item in service.describe(church.db, talk.leader)}
    keys = _keys(talk(talk.leader, REMOVE))
    assert keys and set(keys) <= allowed
    assert not any(REGISTRY[key].writes for key in keys)


def test_name_out_of_scope_behaves_like_an_unknown_name(talk, model):
    answers = []
    for name in ("Rui Fora", "Zita Alheia", "Nome Inventado"):
        answers.append(talk(talk.leader, f"Tira {name} das Crianças"))
        assert model[-1] == f"tira {name.lower()} das departamento"
    assert answers[0] == answers[1] == answers[2]
    talk(talk.admin, "Tira Zita Alheia das Crianças")
    assert model[-1] == "tira zita alheia das departamento"
    talk(talk.admin, "Tira Rui Fora das Crianças")
    assert model[-1] == "tira colaborador das departamento"


def test_function_names_reach_only_who_can_consult_functions(church, monkeypatch):
    monkeypatch.setattr(diagnostics, "functions", lambda *a: [{"label": "Porteiro"}])
    admin = church.person(10, 3, admin=True)
    assert names.mask(church.db, admin, "Suspende o Porteiro", {"function"}) == "suspende o funcao"
    assert names.mask(church.db, admin, "Suspende o Porteiro", {"department"}) == "suspende o porteiro"


def test_common_words_are_not_taken_as_names(monkeypatch):
    monkeypatch.setattr(names, "_options", lambda s, c, field, w: [("x", "x", "Criar Dias"), ("y", "y", "Perfil")])
    assert names.mask(None, None, "criar dias perfil", {"user"}) == "colaborador perfil"
    assert names.mask(None, None, "criar perfil", {"user", "menu"}) == "criar perfil"
    assert names.mask(None, None, "Mostra o #17", {"user"}) == "mostra o colaborador"


def test_chosen_suggestion_keeps_the_names_and_still_asks_to_confirm(talk, model, church, monkeypatch):
    calls = []

    def prepare(session, ctx, key, params):
        calls.append((key, params))
        return {"state": "AGUARDANDO_CONFIRMACAO", "message": "Confirme", "evidence": [], "payload": {}, "fingerprint": "x"}

    monkeypatch.setattr(service, "prepare", prepare)
    monkeypatch.setattr(service, "execute", lambda *a: pytest.fail("não pode executar sem confirmação"))
    monkeypatch.setattr(service, "_lock", lambda *a: None)
    response = service.converse(church.db, talk.admin, REMOVE, "user.remove_department", {}, True)
    for field in response.get("fields", []):
        response = service.converse(church.db, talk.admin, "", "user.remove_department", {field: "Colaborador"})
    assert calls == [("user.remove_department", calls[0][1])]
    assert calls[0][1]["user"] == "#2" and calls[0][1]["department"] == "Crianças"
    assert response["state"] == "AGUARDANDO_CONFIRMACAO" and response["confirmation"]


def test_chosen_suggestion_with_a_partial_name_asks_which_person(talk, model, church):
    response = service.converse(church.db, talk.admin, "Tira a Ana das Crianças", "user.remove_department", {}, True)
    assert response["option_field"] == "user" and response["options"] == ["Ana Dentro (#2)", "Ana Fora (#3)"]


def test_chosen_suggestion_without_permission_is_refused(talk, model, church):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        service.converse(church.db, talk.leader, REMOVE, "user.remove_department", {}, True)
    assert error.value.status_code == 403


def test_without_model_or_with_a_failure_the_adam_answers_as_before(talk, model, monkeypatch, caplog):
    def broken(text):
        raise RuntimeError(text)

    monkeypatch.setattr(similarity, "_index", (broken, similarity._index[1]))
    failed = talk(talk.admin, REMOVE)
    monkeypatch.setattr(similarity, "_index", None)
    absent = talk(talk.admin, REMOVE)
    assert failed == absent and failed["message"] == "Escolha uma capacidade disponível." and "suggested" not in failed
    # A frase nunca vai para os registos.
    assert "sugestão falhou type=RuntimeError" in caplog.text and "tira" not in caplog.text.lower()


def test_missing_model_folder_does_not_break_the_start(monkeypatch, tmp_path):
    monkeypatch.setattr(similarity, "_index", None)
    monkeypatch.setenv("ADAM_SIMILARITY_MODEL_DIR", str(tmp_path))
    similarity.load()
    assert not similarity.ready()
    monkeypatch.setenv("ADAM_SIMILARITY_MODEL_DIR", "")
    monkeypatch.setattr(threading, "Thread", lambda **k: pytest.fail("desligada não carrega"))
    similarity.start()


def test_a_phrase_the_rules_understand_does_not_reach_the_model(talk, model):
    talk(talk.admin, "Quantos colaboradores temos?")
    assert model == []


def test_examples_use_known_capabilities_and_are_not_the_evaluation_phrases():
    pairs = similarity.examples()
    assert {key for _, key in pairs} <= set(REGISTRY) and len(pairs) > 250
    evaluation = json.loads((Path(__file__).parent / "data" / "frases_a2.json").read_text(encoding="utf-8"))
    assert not {catalog.normalize(item["frase"]) for item in evaluation} & {phrase for phrase, _ in pairs}
