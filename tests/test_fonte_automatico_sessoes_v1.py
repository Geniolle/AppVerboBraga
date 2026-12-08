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
