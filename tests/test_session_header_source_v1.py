from pathlib import Path

from appgenesis.services.profile import _resolve_session_menu_header_options_v1

PROJECT_ROOT = Path(__file__).resolve().parents[1]
JS_PATH = PROJECT_ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js"

SETTINGS = [
    {
        "key": "sessoes",
        "process_additional_fields": [
            {"key": "sessoes_header", "field_type": "header", "label": "Sessões"},
            {"key": "departamentos_header", "field_type": "header", "label": "Departamentos"},
            {"key": "custom_nome", "field_type": "text", "label": "Nome"},
        ],
    }
]


def test_header_options_without_saved_header_return_all_headers() -> None:
    options = _resolve_session_menu_header_options_v1(menu_key="sessoes", sidebar_menu_settings=SETTINGS)
    assert [option["value"] for option in options] == ["sessoes_header", "departamentos_header"]


def test_header_options_with_saved_header_return_only_that_header() -> None:
    options = _resolve_session_menu_header_options_v1(
        menu_key="sessoes",
        sidebar_menu_settings=SETTINGS,
        header_key="departamentos_header",
    )
    assert [option["value"] for option in options] == ["departamentos_header"]


def test_header_options_with_unknown_saved_header_return_empty() -> None:
    options = _resolve_session_menu_header_options_v1(
        menu_key="sessoes",
        sidebar_menu_settings=SETTINGS,
        header_key="nao_existe",
    )
    assert options == []


def test_header_select_is_editable_and_read_on_save() -> None:
    js = JS_PATH.read_text(encoding="utf-8")
    assert 'select.setAttribute("data-additional-field-editor-source-header-key", "");' in js
    assert "select.disabled" not in js
    assert "getSessionHeaderKey_v3(editor)" in js
    assert 'refreshSessionSource_v3(root, selectedValues || {' in js
