"""Pendências no Home e no sino: regra configurada no processo e destinatários por permissão."""

import json
from types import SimpleNamespace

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
    monkeypatch.setattr(af, "object_field_modes_v1", lambda *a, **k: modes)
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
