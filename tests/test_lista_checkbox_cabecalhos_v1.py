from pathlib import Path

from appgenesis.services.process_settings.normalizers import (
    _normalize_additional_field_button_style_for_type,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_list_accepts_checkbox_button_style() -> None:
    assert _normalize_additional_field_button_style_for_type("list", "checkbox") == "checkbox"


def test_flag_checkbox_style_still_normalized_as_flag() -> None:
    assert _normalize_additional_field_button_style_for_type("flag", "checkbox") == "checkbox"


def test_template_renders_list_checkbox_group() -> None:
    template_text = (PROJECT_ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")

    assert 'custom_type == "list" and custom_meta.get("button_style") == "checkbox"' in template_text
    assert "profile-custom-checkbox-group-v1" in template_text
    assert "custom_selected_values" in template_text


def test_editor_treats_checkbox_as_list_button_style() -> None:
    js_text = (
        PROJECT_ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js"
    ).read_text(encoding="utf-8")

    assert 'LIST_FIELD_BUTTON_STYLES_V3 = new Set(["checkbox", "radio", "segmented", "confirm"])' in js_text
    # Flag com estilo checkbox continua flag (não vira lista).
    assert 'LIST_BUTTON_STYLES_V3 = new Set(["radio", "segmented", "confirm"])' in js_text


class _FakeMultiForm:
    def __init__(self, data: dict[str, list[str]]) -> None:
        self._data = data

    def getlist(self, key: str) -> list[str]:
        return list(self._data.get(key, []))

    def get(self, key: str, default=None):
        values = self._data.get(key)
        return values[-1] if values else default


def test_submitted_list_checkbox_values_joined() -> None:
    from appgenesis.routes.profile.handlers.process_data import _submitted_process_field_value_v1

    form = _FakeMultiForm({"process_field__x": ["Sessões", "Departamentos"]})
    assert _submitted_process_field_value_v1(form, "process_field__x", "list") == "Sessões, Departamentos"


def test_submitted_text_value_unchanged() -> None:
    from appgenesis.routes.profile.handlers.process_data import _submitted_process_field_value_v1

    form = _FakeMultiForm({"process_field__t": [" abc "]})
    assert _submitted_process_field_value_v1(form, "process_field__t", "text") == "abc"


def test_dynamic_card_renders_checkbox_for_list_button_style() -> None:
    card_js = (
        PROJECT_ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js"
    ).read_text(encoding="utf-8")
    meta_js = (
        PROJECT_ROOT / "static" / "js" / "new_user" / "02_menu_config.js"
    ).read_text(encoding="utf-8")

    assert 'fieldType === "list" && field.buttonStyle === "checkbox"' in card_js
    assert "buttonStyle: String(option.button_style" in meta_js
    assert "buttonStyle: fieldMeta.buttonStyle" in meta_js


def test_editor_saves_button_style_for_list_fields() -> None:
    js_text = (
        PROJECT_ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js"
    ).read_text(encoding="utf-8")

    assert 'selectedType === "flag" || selectedType === "list"' in js_text
    assert "LIST_FIELD_BUTTON_STYLES_V3.has(selectedStyle) ? selectedStyle" in js_text


def test_session_headers_preview_is_labeled_disabled_select() -> None:
    source = (
        PROJECT_ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js"
    ).read_text(encoding="utf-8")
    assert 'select.setAttribute("data-additional-field-session-headers-select", "");' in source
    assert "select.disabled" not in source
    assert "select.size" not in source
    assert 'label.setAttribute("for", "process-additional-field-session-headers-preview-select");' in source
