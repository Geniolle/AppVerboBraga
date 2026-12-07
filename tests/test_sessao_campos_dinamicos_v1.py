"""Sessao (Definicoes): campos dinamicos guardados dentro de cada sessao (1a fatia)."""

from appgenesis.admin_subprocesses.registry import SESSOES_CONFIG
from appgenesis.services.process_settings.normalizers import (
    SIDEBAR_MENU_DEFAULTS,
    _build_sidebar_section_payload,
    normalize_sidebar_sections,
)


def test_sessoes_config_uses_dynamic_fields_from_sessoes_menu():
    assert SESSOES_CONFIG.uses_dynamic_fields is True
    assert SESSOES_CONFIG.dynamic_fields_menu_key == "sessoes"
    assert SESSOES_CONFIG.dynamic_fields_section_header_key == "custom_sessao"


def test_sessoes_menu_is_seeded_as_default_sidebar_menu():
    assert any(item["key"] == "sessoes" for item in SIDEBAR_MENU_DEFAULTS)


def test_payload_keeps_dynamic_values_as_clean_strings():
    payload = _build_sidebar_section_payload(
        "sistema",
        "Sistema",
        ["all"],
        "ativo",
        dynamic_values={"cor": " azul ", "": "x"},
    )
    assert payload["dynamic_values"] == {"cor": "azul"}


def test_payload_without_dynamic_values_is_empty_dict():
    payload = _build_sidebar_section_payload("sistema", "Sistema", ["all"], "ativo")
    assert payload["dynamic_values"] == {}


def test_normalize_keeps_dynamic_values_round_trip():
    sections = normalize_sidebar_sections(
        [
            {
                "key": "financeiro",
                "label": "Financeiro",
                "visibility_scope_mode": "all",
                "status": "ativo",
                "dynamic_values": {"responsavel": "Ana"},
            }
        ]
    )
    by_key = {section["key"]: section for section in sections}
    assert by_key["financeiro"]["dynamic_values"] == {"responsavel": "Ana"}


def test_normalize_non_dict_values_are_ignored():
    sections = normalize_sidebar_sections(
        [
            {
                "key": "financeiro",
                "label": "Financeiro",
                "visibility_scope_mode": "all",
                "status": "ativo",
                "dynamic_values": "lixo",
            }
        ]
    )
    by_key = {section["key"]: section for section in sections}
    assert by_key["financeiro"]["dynamic_values"] == {}


def test_sessoes_is_not_a_hardcoded_process_so_fields_are_configurable():
    from appgenesis.services.process_tabs import is_system_hardcoded_process

    assert is_system_hardcoded_process("sessoes") is False
    assert is_system_hardcoded_process("administrativo") is True
