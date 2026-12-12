from appgenesis.services.profile import resolve_field_list_options_v1


def test_active_sessions_list_source_returns_only_active_sidebar_sections():
    sidebar_menu_settings = [
        {
            "key": "administrativo",
            "menu_config": {
                "sidebar_sections": [
                    {"key": "igreja_ativa", "label": "Igreja Ativa", "status": "ativo"},
                    {"key": "campanha_inativa", "label": "Campanha Inativa", "status": "inativo"},
                ]
            },
        }
    ]
    field_definition = {
        "key": "sessao_origem",
        "label": "SESSÃO DA ORIGEM",
        "field_type": "list",
        "list_source_type": "active_sessions",
    }

    options = resolve_field_list_options_v1(
        current_menu_key="perfil_de_autorizacao",
        field_definition=field_definition,
        sidebar_menu_settings=sidebar_menu_settings,
    )
    labels = [option["label"].lower() for option in options]

    assert "igreja ativa" in labels
    assert "campanha inativa" not in labels


def test_active_sessions_is_accepted_by_normalizers():
    from appgenesis.services.process_settings.additional_field_service import (
        _normalize_additional_field_list_source_type_v1,
    )
    from appgenesis.services.process_tabs import _normalize_process_tab_list_source_type_v1

    assert _normalize_additional_field_list_source_type_v1("active_sessions") == "active_sessions"
    assert _normalize_process_tab_list_source_type_v1("active_sessions", {}) == "active_sessions"


def test_menu_options_carry_their_sidebar_section_for_dependent_filter():
    from appgenesis.services.profile import resolve_active_menu_options_v1

    options = resolve_active_menu_options_v1(
        [
            {"key": "empresa", "label": "Empresa", "is_active": True, "is_deleted": False, "sidebar_section_key": "dados_gerais"},
            {"key": "home", "label": "Home", "is_active": True, "is_deleted": False, "sidebar_section_key": "geral"},
        ]
    )
    by_value = {option["value"]: option["section"] for option in options}

    # Cada sessao ganha a opcao 'Todos os menus' (todos@<sessao>) antes dos seus menus.
    assert by_value == {
        "todos@dados_gerais": "dados_gerais",
        "empresa": "dados_gerais",
        "todos@geral": "geral",
        "home": "geral",
    }
    assert [option["value"] for option in options] == ["todos@dados_gerais", "empresa", "todos@geral", "home"]
    assert options[0]["label"] == "Todos os menus"


def test_all_menus_option_has_only_the_all_headers_tab():
    from appgenesis.services.profile import resolve_active_tab_options_v1

    options = resolve_active_tab_options_v1(
        [{"key": "home", "label": "Home", "is_active": True, "is_deleted": False, "sidebar_section_key": "geral"}]
    )
    all_menus_tabs = [option for option in options if option["menu"] == "todos@geral"]

    assert all_menus_tabs == [{"value": "todos@geral:todos", "label": "Todos os cabeçalhos", "menu": "todos@geral"}]


def test_menu_origin_filter_script_is_wired_into_page():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    script = (root / "static" / "js" / "modules" / "auth_profile_menu_origin_filter_v1.js").read_text(encoding="utf-8")
    template = (root / "templates" / "new_user.html").read_text(encoding="utf-8")

    assert 'select[data-depends-on]' in script
    assert "auth_profile_menu_origin_filter_v1.js" in template


def test_tab_options_include_all_headers_option_per_menu_with_tabs():
    from tests.test_administrativo_seed_v1 import seeded_admin_setting
    from appgenesis.services.profile import resolve_active_tab_options_v1

    options = resolve_active_tab_options_v1(
        [
            {"key": "administrativo", "label": "Administrativo", "is_active": True, "is_deleted": False, "sidebar_section_key": "sistema", "process_additional_fields": seeded_admin_setting()["process_additional_fields"]},
        ]
    )
    values = [option["value"] for option in options]

    assert "administrativo:todos" in values
    assert "administrativo:perfil_de_autorizacao" in values
