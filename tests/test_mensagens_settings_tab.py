from __future__ import annotations

from appgenesis.routes.profile.page_handler import (
    _resolve_estruturas_navigation_context_v1,
    _resolve_initial_menu_target,
)
from appgenesis.services.administrativo_seed_v1 import seed_tabs_if_empty_v1
from appgenesis.services.process_tabs import resolve_process_tabs_v1


####################################################################################
# (1) ABA ADMINISTRAVEL EM DEFINICOES
####################################################################################


def test_seed_acrescenta_mensagens_sem_substituir_configuracao_existente():
    original = {
        "additional_fields": [
            {"key": "custom_sessao", "label": "Estrutura", "field_type": "header"},
            {"key": "custom_mensagens", "label": "Envios de mensagem", "field_type": "header"},
        ],
        "sidebar_section": "sistema",
        "requires_admin": True,
        "custom_setting": {"enabled": False},
    }

    seeded = seed_tabs_if_empty_v1("sessoes", original)

    assert seeded["additional_fields"][0]["label"] == "Estrutura"
    assert seeded["additional_fields"][1]["label"] == "Envios de mensagem"
    assert seeded["custom_setting"] == {"enabled": False}
    assert sum(field["key"] == "custom_mensagens" for field in seeded["additional_fields"]) == 1


def test_aba_mensagens_usa_rotulo_configurado_e_card_proprio():
    setting = {
        "key": "sessoes",
        "process_additional_fields": [
            {"key": "custom_mensagens", "label": "Configuração de mensagens", "field_type": "header"}
        ],
    }

    tabs = resolve_process_tabs_v1("sessoes", [setting])

    assert [(tab.key, tab.label, tab.target) for tab in tabs] == [
        ("mensagens", "Configuração de mensagens", "#mensagens-settings-card")
    ]


def test_url_da_aba_mensagens_seleciona_o_card_dela():
    menu, tab = _resolve_estruturas_navigation_context_v1(
        resolved_menu="sessoes",
        resolved_admin_tab="mensagens",
        settings_edit_key="",
        target="",
        sidebar_section_edit_key="",
    )
    target, dynamic_section = _resolve_initial_menu_target(
        resolved_menu=menu,
        resolved_profile_tab="pessoal",
        resolved_admin_tab=tab,
        settings_edit_key="",
        can_manage_tenant_structure=True,
        sidebar_menu_settings=[],
    )

    assert (menu, tab, target, dynamic_section) == (
        "sessoes", "mensagens", "#mensagens-settings-card", ""
    )
