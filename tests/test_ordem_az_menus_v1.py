"""Regra global: menus e abas do Administrativo por ordem A a Z do nome, sem distinguir maiusculas nem acentos."""

from __future__ import annotations

from unittest.mock import patch

from appgenesis.menu_settings import ordenar_menus_az_v1
from appgenesis.services import process_tabs
from appgenesis.services.nome_ordem import chave_ordem_nome_v1


def test_chave_ordem_ignora_maiusculas_e_acentos():
    assert chave_ordem_nome_v1("Árvore") < chave_ordem_nome_v1("Bola")
    assert chave_ordem_nome_v1("Ação") < chave_ordem_nome_v1("Bola")
    assert chave_ordem_nome_v1("adam") == chave_ordem_nome_v1("ADAM")
    assert chave_ordem_nome_v1(None) == ""


def test_menus_ficam_az_mesmo_com_ordem_manual_gravada():
    settings = [
        {"key": "home", "label": "Home", "display_order": 0},
        {"key": "agenda", "label": "Agenda", "display_order": 9},
        {"key": "ausencias", "label": "Ausências", "display_order": 1},
        {"key": "contatos", "label": "contatos", "display_order": 2},
    ]
    assert [row["label"] for row in ordenar_menus_az_v1(settings)] == ["Agenda", "Ausências", "contatos", "Home"]


def test_abas_do_administrativo_por_ordem_az():
    settings = [{
        "key": "administrativo",
        "process_additional_fields": [
            {"key": "custom_utilizador", "label": "Utilizador", "field_type": "header"},
            {"key": "custom_adam", "label": "Adam", "field_type": "header"},
            {"key": "custom_dados_empresa", "label": "Dados da empresa", "field_type": "header"},
        ],
    }]
    with patch("appgenesis.services.transport_requests.transport_enabled", return_value=True):
        tabs = process_tabs._resolve_administrativo_tabs_v1(settings)
    assert [tab.label for tab in tabs] == ["Adam", "Dados da empresa", "Utilizador"]


def test_admin_tab_pedida_abre_a_sua_aba_mesmo_com_alvo_diferente():
    # Entidade abre "#recent-entities-card", mas o alvo da aba e "#create-entity-card": sem a chave, cai na 1.a aba (A a Z).
    from appgenesis.routes.profile.page_handler import _resolve_active_tab_index_v1

    tabs = [
        {"key": "adam", "target": "#adam-settings-card", "dynamic_process_section": ""},
        {"key": "entidade", "target": "#create-entity-card", "dynamic_process_section": ""},
        {"key": "utilizador", "target": "#create-user-card", "dynamic_process_section": ""},
    ]
    idx = _resolve_active_tab_index_v1(
        menu_key="administrativo",
        initial_menu_tabs=tabs,
        initial_menu_target="#recent-entities-card",
        initial_admin_tab="entidade",
    )
    assert idx == 1
    assert _resolve_active_tab_index_v1(
        menu_key="administrativo", initial_menu_tabs=tabs, initial_menu_target="#recent-entities-card",
    ) == 0
