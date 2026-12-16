"""Campos subsequentes com efeito "So leitura": campo bloqueado pelo valor gravado do acionador."""

from starlette.datastructures import FormData

from appgenesis.routes.profile.handlers import process_data
from appgenesis.services.process_settings.subsequent_field_service import (
    normalize_menu_process_subsequent_fields,
)
from appgenesis.services.profile import (
    get_hidden_process_targets_from_rules,
    get_readonly_process_targets_from_rules,
)

READONLY_RULE = {
    "trigger_field": "custom_status_incidente",
    "field_key": "custom_resolucao_do_incidente",
    "operator": "equals",
    "trigger_value": "Concluído",
    "effect": "readonly",
}


def test_config_guarda_efeito_e_aba_so_aceita_mostrar():
    rules = normalize_menu_process_subsequent_fields(
        [
            READONLY_RULE,
            {**READONLY_RULE, "target_type": "section", "field_key": "custom_aba"},
            {**READONLY_RULE, "field_key": "custom_outro", "effect": ""},
        ]
    )
    assert [rule["effect"] for rule in rules] == ["readonly", "show", "show"]


def test_regra_so_leitura_nao_oculta_campo():
    hidden = get_hidden_process_targets_from_rules([READONLY_RULE], {"custom_status_incidente": "Aberto"})
    assert hidden == set()


def test_bloqueia_so_com_valor_gravado_e_atual_cumpridos():
    saved = {"custom_status_incidente": "Concluído"}
    assert get_readonly_process_targets_from_rules([READONLY_RULE], saved, saved) == {
        "custom_resolucao_do_incidente"
    }
    # Mudou o Status na edicao: campo liberta.
    assert get_readonly_process_targets_from_rules(
        [READONLY_RULE], saved, {"custom_status_incidente": "Em andamento"}
    ) == set()
    # Registo gravado noutro estado: concluir na mesma edicao nao bloqueia.
    assert get_readonly_process_targets_from_rules(
        [READONLY_RULE], {"custom_status_incidente": "Aberto"}, saved
    ) == set()
    # Registo novo: nunca bloqueado.
    assert get_readonly_process_targets_from_rules([READONLY_RULE], {}, saved) == set()


class _FakeSession:
    def commit(self):
        pass


def _save(monkeypatch, stored_values, submitted):
    captured = {}
    monkeypatch.setattr(process_data, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(process_data, "others_record_locked_v1", lambda *a, **k: False)
    monkeypatch.setattr(process_data, "object_field_levels_v1", lambda *a, **k: None)
    monkeypatch.setattr(
        process_data, "get_process_record", lambda *a, **k: {"values": dict(stored_values)}
    )

    def _fake_update(session, **kwargs):
        captured.update(kwargs["values"])
        return True

    monkeypatch.setattr(process_data, "update_process_record", _fake_update)
    process_setting = {
        "process_field_options": [
            {"key": "custom_status_incidente", "label": "Status incidente", "field_type": "list"},
            {"key": "custom_resolucao_do_incidente", "label": "Resolução do incidente", "field_type": "text"},
        ],
        "process_subsequent_fields": [READONLY_RULE],
    }
    process_data._save_entity_process_record(
        session=_FakeSession(),
        submitted_form=FormData(
            [(f"process_field__{key}", value) for key, value in submitted.items()]
        ),
        process_setting=process_setting,
        menu_key="app_reporte",
        section_key="",
        section_field_keys=["custom_status_incidente", "custom_resolucao_do_incidente"],
        history_action="update",
        record_id="1",
        entity_id=1,
        user_id=1,
    )
    return captured


def test_servidor_mantem_valor_gravado_quando_bloqueado(monkeypatch):
    stored = {"custom_status_incidente": "Concluído", "custom_resolucao_do_incidente": "Reiniciado"}
    saved = _save(
        monkeypatch,
        stored,
        {"custom_status_incidente": "Concluído", "custom_resolucao_do_incidente": "Alterado"},
    )
    assert saved["custom_resolucao_do_incidente"] == "Reiniciado"


def test_servidor_grava_quando_status_mudou(monkeypatch):
    stored = {"custom_status_incidente": "Concluído", "custom_resolucao_do_incidente": "Reiniciado"}
    saved = _save(
        monkeypatch,
        stored,
        {"custom_status_incidente": "Em andamento", "custom_resolucao_do_incidente": "Alterado"},
    )
    assert saved["custom_resolucao_do_incidente"] == "Alterado"
    assert saved["custom_status_incidente"] == "Em andamento"


def test_ui_tem_efeito_e_runtime_aplica_bloqueio():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    template = (root / "templates" / "new_user.html").read_text(encoding="utf-8")
    manager = (root / "static/js/modules/process_subsequent_fields_manager_v1.js").read_text(encoding="utf-8")
    runtime = (root / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert 'data-process-subsequent-effect' in template
    assert 'name="subsequent_effect"' in template
    assert '"subsequent_effect"' in manager
    assert "getReadonlyProcessTargets(" in runtime


def test_cadeado_so_nas_regras_que_o_pedem():
    rules = normalize_menu_process_subsequent_fields(
        [
            {**READONLY_RULE, "show_lock": "1"},
            {**READONLY_RULE, "field_key": "custom_outro"},
            {**READONLY_RULE, "field_key": "custom_mostrar", "effect": "show", "show_lock": "1"},
        ]
    )
    assert [rule["show_lock"] for rule in rules] == [True, False, False]
    # A configuracao gravada (booleano) sobrevive a nova normalizacao.
    assert normalize_menu_process_subsequent_fields(rules) == rules
