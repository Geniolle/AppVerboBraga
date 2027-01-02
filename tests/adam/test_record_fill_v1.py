"""O Adam pergunta os campos de um registo e entrega-os ao formulário do site. Nunca grava."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_api_app_v1 as base  # noqa: E402
from appgenesis.domains.adam import context, dialogue, record_fill, service  # noqa: E402
from appgenesis.models import SidebarMenuSetting  # noqa: E402
from appgenesis.models.process_record import ProcessRecord  # noqa: E402
from appgenesis.services.entity_menu_data import get_entity_menu_data, set_entity_menu_data  # noqa: E402
from appgenesis.services.request_cache import request_cache  # noqa: E402

factory = base.factory
TODAY = date(2027, 1, 3)
TAB, DAY, KIND, ROOM, COUNT, TEXT, ISSUE, NOTE = (
    "custom_reporte", "custom_data", "custom_tipo", "custom_sala", "custom_quantidade", "custom_resumo", "custom_incidente", "custom_nota")


def _list(key, label, items, **extra):
    return {"key": key, "label": label, "field_type": "list", "is_required": True, "list_source_type": "manual",
            "manual_list_key": f"l_{key}", "manual_list_items": items, **extra}


FIELDS = [
    {"key": TAB, "label": "Reporte sala", "field_type": "header"},
    {"key": DAY, "label": "Data", "field_type": "date", "is_required": True},
    _list(KIND, "Tipo de registo", ["Aula", "Justificativa"]),
    _list(ROOM, "Sala", ["Sala 1", "Sala 2", "Berçário"]),
    {"key": COUNT, "label": "Quantidade", "field_type": "number", "is_required": True},
    {"key": "custom_responsavel", "label": "Responsável", "field_type": "nome", "is_required": True, "auto_fill": "utilizador_logado"},
    {"key": TEXT, "label": "Resumo da aula", "field_type": "longtext", "is_required": True},
    {"key": ISSUE, "label": "Informar incidente na aula", "field_type": "flag"},
    {"key": NOTE, "label": "Nota", "field_type": "text"},
]
SUMMARY = "Obrigado! Quem quis eliminar o pecado? Falámos de Noé, não esquece. Nada a cancelar? Sim. " * 8


def _menu(label, fields=FIELDS, rules=True, **extra):
    keys = [item["key"] for item in fields if item["field_type"] != "header"]
    return label, json.dumps({
        "requires_admin": False, "shared_records": True, "process_list_config": {"layout": "list"}, "process_layout": "list",
        "sidebar_section": "igreja", "additional_fields": fields, "visible_fields": keys, "process_visible_fields": keys,
        "visible_field_headers": {key: TAB for key in keys},
        "process_visible_field_rows": [{"field_key": key, "header_key": TAB} for key in keys],
        "subsequent_fields": [{"key": "r1", "trigger_field": KIND, "field_key": COUNT, "operator": "equals",
                               "trigger_value": "Aula"}] if rules else [], **extra})


@pytest.fixture
def chat(factory, monkeypatch):
    """Conversa de um líder com criação de registos; permissões, campos e regras são os oficiais."""
    levels = {"app_reporte": "v2:exibir,criar", "ausencias": "v2:exibir,criar", "fechado": "v2:exibir", "adam": "v2:exibir"}
    profiles = [{"key": f"p_{key}", "status": "ativo", "menu_origin": key, "authorization_level": level,
                 **({"tab_origin": "adam:todos"} if key == "adam" else {})} for key, level in levels.items()]
    functions = [{**base.FUNCTIONS[1], "authorization_profiles": [item["key"] for item in profiles]}]
    monkeypatch.setattr(base.access_filter.FunctionsAdminRepository, "list_rows", lambda *a, **k: functions)
    monkeypatch.setattr(base.access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda *a, **k: profiles)
    monkeypatch.setattr(record_fill, "today", lambda: TODAY)
    simple = [FIELDS[0], FIELDS[1]]
    with factory() as session:
        for key, (label, config) in {
            "app_reporte": _menu("Reporte Infantil"), "ausencias": _menu("Ausências", simple, False),
            "fechado": _menu("Inventário", simple, False),
        }.items():
            session.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=label, menu_config=config))
        session.commit()
    user = {"id": base.LIDER, "login_email": f"u{base.LIDER}@x.pt", "full_name": "Líder Teste"}

    class Chat:
        settings = {"enabled": True, "fill_records": True}
        draft = None

        def __call__(self, message, capability=None, app=False, **extra):
            with request_cache(), factory() as session:
                set_entity_menu_data(session, 1, "adam", "settings", self.settings)
                ctx = context.build_context(session, user, 1, app=app)
                out = service.converse(session, ctx, message, capability, {}, **extra)
                session.commit()
            self.draft = (out.get("question") or {}).get("id")
            return out

        def reply(self, message):
            return self(message, draft=self.draft)

        def run(self, *messages):
            return [self.reply(message) for message in messages][-1]

        def count(self):
            with factory() as session:
                return session.scalar(select(func.count()).select_from(ProcessRecord))

        def stored(self):
            with factory() as session:
                return get_entity_menu_data(session, 1, "adam", f"actor_{base.LIDER}", {})

    chat = Chat()
    chat.levels, chat.profiles = levels, profiles
    yield chat
    dialogue.clear(1, base.LIDER)
    record_fill._DRAFTS.clear()


# ###################################################################################
# (1) CONVERSA COMPLETA
# ###################################################################################


def test_asks_only_what_is_missing_and_hands_over_the_form(chat):
    before = chat.count()
    out = chat("Reporte departamento infantil")
    assert out["message"] == "Vamos a isso. Data: que dia?"
    assert out["question"]["options"] == ["Hoje (03/01/2027)"] and out["question"]["commands"] == ["Cancelar"]
    out = chat.reply("Hoje (03/01/2027)")
    assert out["message"] == "Tipo de registo: qual?" and out["question"]["options"] == ["Aula", "Justificativa"]
    assert chat.reply("aula")["message"] == "Sala: qual?"
    assert chat.reply("bercario")["message"] == "Quantidade: que número?"
    out = chat.reply("foram 12 crianças")
    assert out["message"] == "Resumo da aula:" and out["question"]["max_length"] == record_fill.MAX_ANSWER
    out = chat.reply(SUMMARY)
    assert out["message"] == "Informar incidente na aula?" and out["question"]["options"] == ["Sim", "Não"]
    out = chat.reply("não")
    assert out["state"] == "CONCLUIDO" and "ainda nada foi gravado" in out["message"] and "question" not in out
    assert out["open_form"] == {"menu": "app_reporte", "tab": TAB, "values": {
        DAY: "2027-01-03", KIND: "Aula", ROOM: "Berçário", COUNT: "12", TEXT: SUMMARY.strip(), ISSUE: "0"}}
    assert chat.count() == before


def test_justification_has_no_quantity(chat):
    chat("Quero lançar um reporte")
    assert chat.run("ontem", "Justificativa", "sala 1")["message"] == "Resumo da aula:"


def test_invalid_answers_are_refused_and_asked_again(chat):
    chat("Quero preencher o reporte infantil")
    assert chat.reply("sei lá")["message"] == "Não percebi a data. Escreva dia/mês/ano. Data: que dia?"
    assert chat.run("3/1", "Aula", "Sala 9")["message"] == "Essa opção não existe na lista. Sala: qual?"
    assert chat.reply("sala")["message"].startswith("Essa opção não existe")
    assert chat.run("Sala 2", "muitas")["message"] == "Preciso de um número. Quantidade: que número?"
    assert chat.reply("saltar")["message"] == "Este campo é obrigatório. Quantidade: que número?"


def test_back_corrects_and_drops_what_no_longer_applies(chat):
    chat("Quero lançar um reporte")
    chat.run("hoje", "Aula", "Sala 1", "12")
    for _ in range(3):
        out = chat.reply("voltar")
    assert out["message"] == "Tipo de registo: qual?"
    out = chat.run("Justificativa", "Sala 2", "Feriado", "saltar")
    assert out["open_form"]["values"] == {DAY: "2027-01-03", KIND: "Justificativa", ROOM: "Sala 2", TEXT: "Feriado"}


def test_cancel_and_old_draft(chat):
    chat("Quero lançar um reporte")
    old = chat.draft
    assert chat.reply("cancelar")["state"] == "CANCELADO"
    out = chat("Quem é o líder das Crianças?", draft=old)
    assert out["state"] == "BLOQUEADO" and "expirou" in out["message"]


def test_draft_expires_after_thirty_minutes(chat, monkeypatch):
    chat("Quero lançar um reporte")
    now = record_fill.time.monotonic()
    monkeypatch.setattr(record_fill.time, "monotonic", lambda: now + record_fill.TTL_SECONDS + 1)
    assert chat.reply("hoje")["state"] == "BLOQUEADO"


def test_message_without_the_draft_is_a_normal_question(chat):
    """Página recarregada a meio: a pergunta seguinte não entra no resumo da aula."""
    chat("Quero lançar um reporte")
    assert "question" not in chat("Como funciona o reporte infantil?")


# ###################################################################################
# (2) ESCOLHER O PROCESSO
# ###################################################################################


def test_picker_offers_only_processes_where_records_can_be_created(chat):
    out = chat("Preencher um registo", capability="record.fill")
    assert sorted(out["question"]["options"]) == ["Ausências", "Reporte Infantil"]
    out = chat.reply("ausencias")
    assert out["message"] == "Data: que dia?" and out["question"]["commands"] == ["Voltar", "Cancelar"]
    assert chat.reply("voltar")["message"] == "Em que processo quer criar o registo?"


@pytest.mark.parametrize("message", [
    "Olá Adam, quero lançar um reporte", "lanço um reporte", "Podes preencher o reporte infantil?", "novo reporte",
    "preciso de registar um reporte", "Reporte Infantil", "Adam, ajuda-me a preencher o reporte",
])
def test_requests(chat, message):
    assert chat(message)["message"].endswith("Data: que dia?")


def test_a_different_name_is_confirmed(chat):
    out = chat("Quero lançar um reporte financeiro")
    assert out["question"]["options"] == ["Reporte Infantil"]


@pytest.mark.parametrize("message", [
    "Como faço para lançar um reporte?", "Como lanço um reporte?", "Onde é que lanço o reporte?", "Não quero lançar um reporte",
    "Quero criar um departamento", "Porque não consigo criar um reporte?", "Quem pode preencher o reporte?",
    "Quero lançar um inventário", "Quero fazer uma pergunta sobre as ausências", "O que posso fazer no Reporte Infantil?",
])
def test_other_questions_keep_their_answer(chat, message):
    assert "question" not in chat(message)


# ###################################################################################
# (3) OPÇÃO DA ENTIDADE, PERMISSÕES E PRIVACIDADE
# ###################################################################################


@pytest.mark.parametrize("settings, app", [({"enabled": True}, False), ({"enabled": True, "fill_records": True}, True)])
def test_without_the_option_or_in_the_app_the_guide_answers(chat, settings, app):
    chat.settings = settings
    out = chat("Quero lançar um reporte", app=app)
    assert "question" not in out and "Reporte Infantil" in out["message"]
    with pytest.raises(HTTPException):
        chat("Preencher um registo", capability="record.fill", app=app)


def test_permission_removed_midway_stops(chat):
    chat("Quero lançar um reporte")
    chat.profiles[0]["authorization_level"] = "v2:exibir"
    out = chat.reply("hoje")
    assert out["state"] == "SEM_PERMISSAO" and "open_form" not in out
    chat("Quero lançar uma ausência")
    chat.settings = {"enabled": True}
    with pytest.raises(HTTPException):
        chat.reply("hoje")


def test_field_outside_the_profile_is_never_asked(chat):
    chat.profiles[0]["objeto"] = f"app_reporte.{DAY},app_reporte.{ROOM}"
    # Com Objeto definido, a regra oficial só liberta campos a quem tem "editar".
    chat.profiles[0]["authorization_level"] = "v2:exibir,criar,editar"
    chat("Quero lançar um reporte")
    out = chat.run("hoje", "Sala 1")
    assert set(out["open_form"]["values"]) == {DAY, ROOM}


def test_answers_never_reach_the_history(chat):
    chat("Quero lançar um reporte")
    chat.run("hoje", "Aula", "Sala 1", "12", "segredo da aula", "sim")
    stored = chat.stored()
    assert [item["state"] for item in stored["history"]] == ["A_PREENCHER", "CONCLUIDO"]
    assert "segredo" not in json.dumps(stored) and "Sala 1" not in json.dumps(stored)


# ###################################################################################
# (4) LEITURA DAS RESPOSTAS
# ###################################################################################


@pytest.mark.parametrize("text, expected", [
    ("hoje", "2027-01-03"), ("foi ontem", "2027-01-02"), ("28/12", "2026-12-28"), ("3-1-27", "2027-01-03"),
    ("2026-12-27", "2026-12-27"), ("dia 2 de janeiro", "2027-01-02"), ("1 de março de 2026", "2026-03-01"),
    ("31/02/2027", None), ("domingo", None), ("29/2", None),
])
def test_dates(monkeypatch, text, expected):
    monkeypatch.setattr(record_fill, "today", lambda: TODAY)
    assert record_fill.read_answer({"type": "date"}, text)[0] == expected


@pytest.mark.parametrize("kind, text, expected", [
    ("number", "12", "12"), ("number", "12,5", "12.5"), ("number", "12 ou 13", None), ("number", "1.000,5", None),
    ("time", "às 15h30", "15:30"), ("time", "9:05", "09:05"), ("time", "10 horas", "10:00"), ("time", "25:00", None),
    ("flag", "Sim, houve", "1"), ("flag", "não houve", None), ("flag", "talvez", None), ("text", "  olá ", "olá"), ("text", " ", None),
])
def test_other_types(kind, text, expected):
    value, problem = record_fill.read_answer({"type": kind}, text)
    assert value == expected and bool(problem) == (expected is None)


def test_lists():
    item = {"type": "list", "options": ["Sala 1", "Sala 10", "Ana, Rui"], "multiple": False}
    assert [record_fill.read_answer(item, text)[0] for text in ("SALA 1", "10", "sala", "ana rui")] == ["Sala 1", "Sala 10", None, "Ana, Rui"]
    assert record_fill.read_answer({**item, "multiple": True}, "sala 1, 10")[0] == "Sala 1, Sala 10"
    assert record_fill.read_answer({**item, "multiple": True}, "sala 1, 11")[0] is None


def test_today_follows_lisbon():
    assert abs(record_fill.today() - date.today()) <= timedelta(days=1)
