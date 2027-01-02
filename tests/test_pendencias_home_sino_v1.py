"""Pendências no Home e no sino: regra configurada no processo e destinatários por permissão."""

import json
from types import SimpleNamespace

from jinja2 import Environment, FileSystemLoader

from appgenesis.services import access_filter as af
from appgenesis.services import pending_records as pr

RULE = {"field_key": "custom_incidente", "value": "Sim", "done_field_key": "custom_status",
        "done_value": "Concluído", "title": "Resoluções pendentes"}


def _record(record_id="1", state="ativo", incidente="1", status="Em espera"):
    return {"record_id": record_id, "state": state, "section_key": "custom_aba",
            "values": {"custom_data": "2026-12-13", "custom_incidente": incidente, "custom_status": status}}


def test_so_fica_pendente_o_ativo_com_incidente_por_concluir():
    rule = pr.normalize_pending_rule_v1(RULE)
    assert pr.is_record_pending_v1(rule, _record())
    assert pr.is_record_pending_v1(rule, _record(status=""))
    assert not pr.is_record_pending_v1(rule, _record(state="inativo"))
    assert not pr.is_record_pending_v1(rule, _record(incidente="0"))
    assert not pr.is_record_pending_v1(rule, _record(status="concluido"))


def test_regra_incompleta_nao_faz_nada():
    assert pr.normalize_pending_rule_v1({**RULE, "done_value": ""}) == {}
    assert pr.normalize_pending_rule_v1(None) == {}


def _blocks(monkeypatch, *, modes, scope="todos", can_edit=True, visible=("app_reporte",)):
    monkeypatch.setattr(af, "can_act_on_menu_v1", lambda *a, **k: can_edit)
    monkeypatch.setattr(af, "record_scope_for_menu_v1", lambda *a, **k: scope)
    monkeypatch.setattr(
        af,
        "object_field_levels_v1",
        lambda *a, **k: ({key: "edit" in value for key, value in modes.items()} if modes is not None else None),
    )
    settings = [{
        "key": "app_reporte",
        "label": "Reporte",
        "menu_config": {"pending_rule": RULE},
        "process_field_options": [
            {"key": "custom_data", "label": "Data", "field_type": "date"},
            {"key": "custom_status", "label": "Status", "field_type": "list"},
        ],
        "process_list_columns": [{"field_key": "custom_data", "source_kind": "field"}],
    }]
    return pr.build_pending_blocks_v1(
        object(), entity_id=1, user_id=4, sidebar_menu_settings=settings, visible_menu_keys=visible,
        history_map={"app_reporte": [_record("1"), _record("2", status="Concluído")]},
    )


def test_quem_altera_o_campo_que_fecha_recebe_o_bloco(monkeypatch):
    [block] = _blocks(monkeypatch, modes={"custom_status": {"edit"}})
    assert block["title"] == "Resoluções pendentes"
    assert block["columns"] == ["Data", "Status"]
    assert [(row["record_id"], row["cells"]) for row in block["rows"]] == [("1", ["13/12/2026", "Em espera"])]


def test_sem_restricao_de_objeto_tambem_recebe(monkeypatch):
    assert len(_blocks(monkeypatch, modes=None)) == 1


def test_quem_nao_pode_resolver_nao_recebe(monkeypatch):
    assert _blocks(monkeypatch, modes={"custom_data": {"edit"}}) == []
    assert _blocks(monkeypatch, modes={"custom_status": {"creator"}}) == []
    assert _blocks(monkeypatch, modes=None, scope="proprio") == []
    assert _blocks(monkeypatch, modes=None, can_edit=False) == []
    assert _blocks(monkeypatch, modes=None, visible=()) == []


class _Session:
    def __init__(self, config):
        self.row = SimpleNamespace(menu_config=json.dumps(config))

    def execute(self, *_):
        return SimpleNamespace(scalar_one_or_none=lambda: self.row)

    def commit(self):
        pass


def test_gravar_valida_os_campos_e_tudo_vazio_remove():
    fields = {"additional_fields": [{"key": "custom_incidente"}, {"key": "custom_status"}]}
    session = _Session(fields)
    assert pr.update_sidebar_menu_pending_rule_v1(session, "app_reporte", RULE) == (True, "")
    assert json.loads(session.row.menu_config)["pending_rule"] == RULE
    ok, error = pr.update_sidebar_menu_pending_rule_v1(session, "app_reporte", {**RULE, "field_key": "custom_x"})
    assert not ok and error
    ok, error = pr.update_sidebar_menu_pending_rule_v1(session, "app_reporte", {**RULE, "value": ""})
    assert not ok and error
    assert pr.update_sidebar_menu_pending_rule_v1(session, "app_reporte", {}) == (True, "")
    assert "pending_rule" not in json.loads(session.row.menu_config)


def _bell(**context):
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    return env.get_template("partials/app_shell/user_avatar_v1.html").render(
        current_user={}, user_personal_data={"primary_entity_name": "-"}, **context
    )


def test_sino_abre_popup_com_o_que_ha_por_ver():
    rows = [{"record_id": str(i), "section_key": "custom_aba", "cells": ["13/12/2026", "Aula", "Sala 1", "Ana", "-"]}
            for i in range(7)]
    html = _bell(pending_total=7, support_unread_total=2,
                 pending_blocks=[{"menu_key": "app_reporte", "title": "Pendências", "rows": rows}])
    assert 'popovertarget="bell-popup-v1"' in html
    assert html.count("open_record=") == 5
    assert "13/12/2026 · Aula · Sala 1" in html and "Ana" not in html
    assert "2 novidade(s)" in html and "Ver todas" in html


def test_sino_sem_nada_diz_que_nao_ha_notificacoes():
    html = _bell()
    assert "Sem notificações." in html and "Ver todas" not in html


def _home(**context):
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda key: ""
    totals = {"totals": {"entities": 1, "active_entities": 1, "inactive_entities": 0, "users": 4}}
    return env.get_template("partials/home_summary_card_v1.html").render(
        initial_menu="home", dashboard_data=totals, **context
    )


def test_home_um_card_por_processo_e_resumo_so_para_o_administrativo():
    block = {"menu_key": "app_reporte", "label": "Reporte Infantil", "icon_key": "", "title": "Pendências",
             "columns": [], "rows": [{"record_id": "1", "section_key": "a",
                                      "cells": ["13/12/2026", "Aula", "Sala 1", "Ana", "-"]}]}
    html = _home(pending_blocks=[block], show_system_summary=False)
    assert html.count("<article") == 1 and "Reporte Infantil" in html
    assert "Última: 13/12/2026 · Aula · Sala 1" in html and html.count("open_record=1") == 1
    assert "<details" not in html
    two = {**block, "rows": block["rows"] * 2}
    many = _home(pending_blocks=[two], show_system_summary=False)
    assert "Ver as 2 pendências" in many and "<span>Ana</span>" in many
    assert "Resumo geral" not in html
    assert "Resumo geral" in _home(show_system_summary=True)
    assert "Sem pendências." in _home(show_system_summary=False)


def test_home_convites_por_aceitar_no_lugar_do_resumo():
    rows = [{"full_name": name} for name in ("Rui", "Ana", "Eva", "Bia")]
    html = _home(home_pending_invites=rows, show_system_summary=False)
    assert "Convites por aceitar" in html and '<p class="home-process-count-v1">4</p>' in html
    assert html.index("<li>Ana") < html.index("<li>Bia") < html.index("<li>Rui")
    assert "Ver mais (1)" in html and "admin_tab=utilizador" in html
    assert "Resumo geral" not in html and "home-entities-chart" not in html

    empty = _home(home_pending_invites=[], show_system_summary=False)
    assert "Sem convites por aceitar." in empty and "Sem pendências." not in empty
    assert "Convites por aceitar" not in _home(show_system_summary=True)


def test_home_card_de_suporte_abre_ticket_ou_ve_tickets():
    menu = {"label": "Suporte", "icon_key": ""}
    user = _home(support_home_menu=menu, show_system_summary=False, support_open_total=1,
                 support_active_tickets=[{"subject": "Erro ao gravar", "status_label": "Em análise"}])
    assert "Abrir ticket" in user and "support_new=1" in user
    assert "Última: Erro ao gravar · Em análise" in user and "Sem pendências." not in user
    owner = _home(support_home_menu=menu, show_system_summary=True, support_is_owner=True,
                  support_open_total=3, support_owner_unread_count=1)
    assert "Ver tickets" in owner and "Por responder" in owner and "Abrir ticket" not in owner


def test_valor_inicial_so_quando_abre_pendencia_e_sem_valor():
    config = {"pending_rule": {**RULE, "initial_value": "Em espera"}}
    opens, done = RULE["field_key"].lower(), RULE["done_field_key"].lower()

    values = {opens: "1"}
    pr.apply_initial_value_v1(config, values, {})
    assert values[done] == "Em espera"

    for values, stored in (({opens: "0"}, {}), ({opens: "1"}, {done: "Concluído"})):
        pr.apply_initial_value_v1(config, values, stored)
        assert done not in values

    values = {opens: "1", done: "Em análise"}
    pr.apply_initial_value_v1(config, values, {})
    assert values[done] == "Em análise"
