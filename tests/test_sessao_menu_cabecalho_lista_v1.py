from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import (
    normalize_menu_process_additional_fields,
)
from appgenesis.services.profile import resolve_field_list_options_v1

ROOT = Path(__file__).resolve().parents[1]

SIDEBAR = [
    {
        "key": "agenda",
        "label": "Agenda",
        "sidebar_section": "sessao_a",
        "process_additional_fields": [
            {"key": "custom_cab_geral", "label": "Geral", "field_type": "header"},
            {"key": "custom_campo", "label": "Campo", "field_type": "text"},
            {"key": "custom_cab_extra", "label": "Extra", "field_type": "header"},
        ],
    },
]


def test_opcoes_sessao_menu_listam_so_cabecalhos_do_menu():
    options = resolve_field_list_options_v1(
        current_menu_key="ausencias",
        field_definition={
            "key": "custom_lista",
            "field_type": "list",
            "list_source_type": "active_sessions",
            "automatic_source_section_key": "sessao_a",
            "automatic_source_process_key": "agenda",
        },
        sidebar_menu_settings=SIDEBAR,
    )
    assert [o["value"] for o in options] == ["custom_cab_geral", "custom_cab_extra"]
    assert [o["label"] for o in options] == ["Geral", "Extra"]


def test_menu_inexistente_gera_lista_vazia_sem_quebrar():
    options = resolve_field_list_options_v1(
        current_menu_key="ausencias",
        field_definition={
            "key": "custom_lista",
            "field_type": "list",
            "list_source_type": "active_sessions",
            "automatic_source_process_key": "menu_removido",
        },
        sidebar_menu_settings=SIDEBAR,
    )
    assert options == []


def test_normalizador_preserva_sessao_e_menu_em_sessoes_ativas():
    out = normalize_menu_process_additional_fields([
        {
            "key": "custom_lista",
            "label": "Lista",
            "field_type": "list",
            "list_source_type": "active_sessions",
            "automatic_source_section_key": "sessao_a",
            "automatic_source_process_key": "agenda",
        }
    ])
    assert out[0]["automatic_source_section_key"] == "sessao_a"
    assert out[0]["automatic_source_process_key"] == "agenda"


def test_js_e_template_do_fluxo_sessao_menu_cabecalho():
    js = (ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js").read_text(encoding="utf-8")
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert "refreshSessionSource_v3(root)" in js
    assert "Indisponível (" in js
    assert "data-additional-field-session-source-map" in html
    assert "process_session_source_map" in (ROOT / "appgenesis" / "routes" / "profile" / "page_handler.py").read_text(encoding="utf-8")


def test_sessao_vem_antes_do_menu_no_editor():
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert html.index("data-additional-field-automatic-section-wrap") < html.index(
        "data-additional-field-automatic-process-wrap"
    )


def test_refresh_legado_nao_reconstroi_sessao_menu():
    js = (ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js").read_text(encoding="utf-8")
    start = js.index("function refreshAutomaticSourceOptions_v3(")
    snippet = js[start:start + 600]
    assert 'active_sessions' in snippet or 'isSessionListSource_v3' in snippet


def test_mapa_sessao_menu_inclui_menus_sem_cabecalho():
    src = (ROOT / "appgenesis" / "routes" / "profile" / "page_handler.py").read_text(encoding="utf-8")
    start = src.index("_session_menus_v1: dict")
    end = src.index('settings_edit_data["process_session_source_map"]', start)
    block = src[start:end]
    assert "if _headers_v1:" not in block
