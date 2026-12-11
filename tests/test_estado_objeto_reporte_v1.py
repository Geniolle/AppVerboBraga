"""Estado do registo some do formulario quando o objeto do perfil nao inclui o campo de estado."""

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


def test_no_objeto_means_no_restriction(monkeypatch):
    assert "process_record_state_field_hidden" not in _run(monkeypatch, None)
