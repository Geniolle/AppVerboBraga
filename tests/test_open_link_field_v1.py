"""Campo de texto com icone "abrir link" (open_link) chega ao formulario; so vale para texto."""

from appgenesis.services.process_settings.additional_field_service import normalize_menu_process_additional_fields


def test_open_link_is_kept_only_for_text_fields():
    out = normalize_menu_process_additional_fields([
        {"key": "custom_url", "label": "Url", "field_type": "text", "open_link": True},
        {"key": "custom_data", "label": "Data", "field_type": "date", "open_link": True},
        {"key": "custom_titulo", "label": "Título", "field_type": "text"},
    ])
    by = {f["key"]: f for f in out}
    assert by["custom_url"]["open_link"] is True
    assert "open_link" not in by["custom_data"]
    assert "open_link" not in by["custom_titulo"]


def test_open_link_wired_in_frontend():
    meta = open("static/js/new_user/02_menu_config.js", encoding="utf-8").read()
    card = open("static/js/new_user/06_dynamic_process_card.js", encoding="utf-8").read()
    assert "openLink: Boolean(option.open_link)" in meta and "openLink: Boolean(fieldMeta.openLink)" in meta
    assert "if (field.openLink) {" in card and "process-field-open-link-btn-v1" in card
