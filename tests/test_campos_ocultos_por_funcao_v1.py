"""Campos ocultos por funcao: regra "ocultar" da funcao, so para quem tem a funcao."""

from appgenesis.admin_subprocesses.repositories import functions_repository as fr
from appgenesis.services import function_hidden_rules as fhr
from appgenesis.services.profile import get_hidden_process_targets_from_rules

JUST = {"menu_key": "app_reporte", "trigger_field_key": "custom_tipo", "operator": "equals",
        "trigger_value": "Justificação", "field_key": "custom_quantidade"}


def _hide():
    rule = {"key": "fn_x_0", "trigger_field_key": "custom_tipo", "field_key": "custom_quantidade",
            "operator": "equals", "trigger_value": "Justificação", "effect": "hide"}
    return rule


def test_hide_rule_hides_target_when_met():
    assert get_hidden_process_targets_from_rules([_hide()], {"custom_tipo": "Justificação"}) == {"custom_quantidade"}


def test_hide_rule_not_met_keeps_target():
    assert get_hidden_process_targets_from_rules([_hide()], {"custom_tipo": "Aula"}) == set()


def test_hide_rule_hides_even_when_show_rule_says_visible():
    show = {"key": "s", "trigger_field_key": "custom_tipo", "field_key": "custom_quantidade",
            "operator": "equals", "trigger_value": "Aula", "effect": "show"}
    assert "custom_quantidade" in get_hidden_process_targets_from_rules(
        [show, _hide()], {"custom_tipo": "Justificação"}
    )
    assert "custom_quantidade" not in get_hidden_process_targets_from_rules([show, _hide()], {"custom_tipo": "Aula"})


def test_normalize_hidden_rules_drops_incomplete_and_clears_empty_value():
    rules = fr.normalize_hidden_field_rules([
        {"menu_key": "App_Reporte", "trigger_field_key": "custom_tipo", "operator": "equals",
         "trigger_value": " Justificação ", "field_key": "custom_quantidade"},
        {"menu_key": "app_reporte", "trigger_field_key": "custom_houve", "operator": "is_empty",
         "trigger_value": "x", "field_key": "custom_status"},
        {"menu_key": "app_reporte", "trigger_field_key": "", "field_key": "custom_status"},
    ])
    assert rules == [
        {"menu_key": "app_reporte", "trigger_field_key": "custom_tipo", "operator": "equals",
         "trigger_value": "Justificação", "field_key": "custom_quantidade"},
        {"menu_key": "app_reporte", "trigger_field_key": "custom_houve", "operator": "is_empty",
         "trigger_value": "", "field_key": "custom_status"},
    ]


def test_hidden_rules_only_for_users_with_the_function(monkeypatch):
    functions = [
        {"key": "justif", "status": "ativo", "user_ids": [195], "hidden_field_rules": [JUST]},
        {"key": "outra", "status": "ativo", "user_ids": [196], "hidden_field_rules": [JUST]},
    ]

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return functions

    monkeypatch.setattr(fhr, "FunctionsAdminRepository", _Repo)
    by_menu = fhr.function_hide_rules_by_menu_v1(None, entity_id=1, user_id=195)
    assert list(by_menu) == ["app_reporte"]
    assert by_menu["app_reporte"][0]["effect"] == "hide"
    assert by_menu["app_reporte"][0]["field_key"] == "custom_quantidade"
    assert fhr.function_hide_rules_by_menu_v1(None, entity_id=1, user_id=999) == {}


def test_with_function_rules_does_not_change_original_setting():
    setting = {"key": "app_reporte", "process_subsequent_fields": []}
    merged = fhr.with_function_hide_rules_v1(setting, [_hide()])
    assert len(merged["process_subsequent_fields"]) == 1
    assert setting["process_subsequent_fields"] == []


def test_source_json_lists_process_fields_without_headers():
    import json

    rows = [{"key": "app_reporte", "label": "Reporte Infantil", "additional_fields": [
        {"key": "custom_reporte_sala", "label": "Reporte sala", "field_type": "header"},
        {"key": "custom_tipo", "label": "Tipo de registo", "field_type": "select"},
    ]}]
    menus = json.loads(fr.build_hidden_rules_source_v1(rows))
    assert menus == [{"key": "app_reporte", "label": "Reporte Infantil",
                      "fields": [{"key": "custom_tipo", "label": "Tipo de registo"}]}]


def test_function_hide_rule_uses_trigger_field_key_the_js_reads(monkeypatch):
    # O JS (normalizeProcessSubsequentRules) le trigger_field; sem ele a regra nunca oculta.
    functions = [{"key": "justif", "status": "ativo", "user_ids": [195], "hidden_field_rules": [JUST]}]

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return functions

    monkeypatch.setattr(fhr, "FunctionsAdminRepository", _Repo)
    rule = fhr.function_hide_rules_by_menu_v1(None, entity_id=1, user_id=195)["app_reporte"][0]
    assert rule["trigger_field"] == "custom_tipo"


def test_function_rules_stay_out_of_the_settings_editor(monkeypatch):
    # O editor de Campos subsequentes le "_objeto_full"; gravar as regras da funcao invertia-as para "show".
    from appgenesis.services import page

    own = {"key": "s", "field_key": "custom_status", "effect": "show"}
    monkeypatch.setattr(page, "resolve_allowed_menu_keys_v1", lambda *a, **k: None)
    monkeypatch.setattr(page, "object_field_levels_v1", lambda *a, **k: None)
    monkeypatch.setattr(page, "object_field_modes_v1", lambda *a, **k: None)
    monkeypatch.setattr(page, "function_hide_rules_by_menu_v1", lambda *a, **k: {"app_reporte": [_hide()]})
    rows = [{"key": "app_reporte", "process_subsequent_fields": [own]}]
    page._apply_actor_access_filter_v1(
        None, rows, {"app_reporte"}, actor_user_id=None, selected_entity_id=1, current_entity_scope="legado"
    )
    assert rows[0]["process_subsequent_fields"] == [own, _hide()]
    assert rows[0]["_objeto_full"]["process_subsequent_fields"] == [own]
