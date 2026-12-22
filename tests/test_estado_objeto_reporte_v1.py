"""Estado do registo some do formulario quando o objeto do perfil nao inclui o campo de estado."""

from pathlib import Path

from appgenesis.services import page


def _run(monkeypatch, levels):
    monkeypatch.setattr(page, "resolve_allowed_menu_keys_v1", lambda *a, **k: None)
    monkeypatch.setattr(page, "object_field_levels_v1", lambda *a, **k: levels)
    rows = [{
        "key": "app_reporte",
        "process_record_status_field_key": "custom_estado",
        "process_visible_field_rows": [],
        "process_field_options": [],
        "process_additional_fields": [],
    }]
    page._apply_actor_access_filter_v1(
        None, rows, {"app_reporte"}, actor_user_id=None, selected_entity_id=1, current_entity_scope="legado"
    )
    return rows[0]


def test_state_hidden_when_objeto_lacks_status_field(monkeypatch):
    assert _run(monkeypatch, {"custom_data": True}).get("process_record_state_field_hidden") is True


def test_state_visible_when_objeto_has_status_field(monkeypatch):
    assert "process_record_state_field_hidden" not in _run(monkeypatch, {"custom_estado": True})


def test_state_locked_when_objeto_only_views_it(monkeypatch):
    so_ver = _run(monkeypatch, {"custom_estado": False})
    assert so_ver.get("process_record_state_field_readonly") is True
    assert "process_record_state_field_hidden" not in so_ver
    for levels in ({"custom_estado": True}, {"custom_data": True}, None):
        assert "process_record_state_field_readonly" not in _run(monkeypatch, levels)
    config = Path("static/js/new_user/01_state.js").read_text(encoding="utf-8")
    assert "stateFieldReadonly: Boolean(setting && setting.process_record_state_field_readonly)" in config
    card = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "layoutConfig && layoutConfig.stateFieldReadonly" in card


def test_no_objeto_means_no_restriction(monkeypatch):
    assert "process_record_state_field_hidden" not in _run(monkeypatch, None)


def test_incident_fields_hidden_without_incident():
    from appgenesis.services.profile import get_hidden_process_targets_from_rules

    rules = [
        {"key": "inc_custom_status", "trigger_field_key": "custom_houve_algum_problema", "field_key": "custom_status",
         "operator": "equals", "trigger_value": "1", "effect": "show", "target_type": "field"},
    ]
    assert "custom_status" in get_hidden_process_targets_from_rules(rules, {"custom_houve_algum_problema": "0"})
    assert "custom_status" not in get_hidden_process_targets_from_rules(rules, {"custom_houve_algum_problema": "1"})


def test_coluna_estado_segue_o_objeto_na_lista():
    js = Path("static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert "layoutConfig.stateEnabled && !layoutConfig.stateFieldHidden" in js
    assert 'sourceKind === "status" && showStateColumn' in js
    assert "!hasStatusColumn && showStateColumn" in js
