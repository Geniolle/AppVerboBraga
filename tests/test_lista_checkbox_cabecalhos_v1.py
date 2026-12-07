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
