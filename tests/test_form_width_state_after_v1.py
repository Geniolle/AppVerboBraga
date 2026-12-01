"""Layout por campo (form_width compact, state_after) chega ao formulario pela normalizacao."""

from appgenesis.services.process_settings.additional_field_service import normalize_menu_process_additional_fields


def test_layout_keys_are_kept_by_the_normalizer():
    out = normalize_menu_process_additional_fields([
        {"key": "custom_responsavel", "label": "Responsável", "field_type": "text", "form_width": "compact", "state_after": True},
        {"key": "custom_horario", "label": "Horário", "field_type": "time", "form_width": "compact"},
    ])
    by = {f["key"]: f for f in out}
    assert by["custom_responsavel"]["form_width"] == "compact" and by["custom_responsavel"]["state_after"] is True
    assert by["custom_horario"]["form_width"] == "compact" and "state_after" not in by["custom_horario"]
