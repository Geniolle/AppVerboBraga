from pathlib import Path

from appgenesis.services.profile import normalize_process_list_source_type_v1

ROOT = Path(__file__).resolve().parents[1]


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_automatico_source_type_is_kept_by_server_normalizer():
    assert normalize_process_list_source_type_v1("automatic_sessions") == "automatic_sessions"
    assert normalize_process_list_source_type_v1("active_sessions") == "active_sessions"


def test_automatico_option_is_offered_in_source_select():
    template = _read("templates/new_user.html")
    assert '<option value="automatic_sessions">Automático</option>' in template


def test_automatico_shows_session_menu_header_fields_in_editor():
    js = _read("static/js/modules/process_additional_fields_manager_v3.js")
    assert 'return clean === "active_sessions" || clean === "automatic_sessions";' in js
    assert "isSessionSource = isListField && isSessionListSource_v3(listSourceType);" in js


def test_escolher_menu_nao_apaga_sessao_automatica():
    js = _read("static/js/modules/process_additional_fields_manager_v3.js")
    assert 'sectionKey: "",\n          fieldKey: ""' not in js
    assert 'sectionKey: getInputValue_v3(getSourceScope_v3(root), "[data-additional-field-editor-source-section-key]")' in js


def test_automatico_cabecalho_departamentos_resolve_departamentos_ativos():
    from appgenesis.services.profile import resolve_field_list_options_v1

    options = resolve_field_list_options_v1(
        current_menu_key="agenda",
        field_definition={
            "key": "custom_departamento",
            "field_type": "list",
            "list_source_type": "automatic_sessions",
            "automatic_source_section_key": "sistema",
            "automatic_source_process_key": "sessoes",
            "automatic_source_field_key": "custom_departamentos",
        },
        sidebar_menu_settings=[],
        department_options=[{"value": "5", "label": "Diaconato"}, {"value": "6", "label": "Louvor"}],
    )
    assert [option["label"] for option in options] == ["Diaconato", "Louvor"]
