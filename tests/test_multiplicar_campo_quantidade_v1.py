"""Multiplicar ligado a um campo de quantidade (docs/specs/multiplicar-campo-quantidade-v1.md)."""

from __future__ import annotations

from appgenesis.routes.profile.handlers.profile_common import _normalize_process_quantity_rules
from appgenesis.services.process_settings.additional_field_service import _sync_multiply_group_rule_v1
from appgenesis.services.process_settings.multiply_link import apply_multiply_quantity_link_v1

A, B, C = {"nome": "A"}, {"nome": "B"}, {"nome": "C"}


def _apply(submitted, stored, new, old):
    return apply_multiply_quantity_link_v1(submitted, stored, new, old, 10)


def test_numero_manda_no_numero_de_linhas():
    assert _apply([A, B, C], [], "2", "") == ([A, B], False)
    assert _apply([], [], "", None) == ([], False)


def test_diminuir_com_dados_na_linha_a_mais_e_recusado():
    items, blocked = _apply([A, B], [A, B, C], "2", "3")
    assert blocked and items == [A, B, C]
    assert _apply([], [A], "", "1")[1]


def test_diminuir_com_a_linha_a_mais_vazia_e_aceite():
    assert _apply([A, B], [A, B], "2", "3") == ([A, B], False)


def test_dados_anteriores_a_ligacao_nunca_se_apagam():
    assert _apply([], [A, B], "", None) == ([A, B], False)
    assert _apply([A], [A, B], "1", "1") == ([A, B], False)


def test_regra_guarda_e_preserva_o_campo_de_quantidade():
    config: dict = {}
    _sync_multiply_group_rule_v1(config, "custom_nome", "Nome", ["custom_nome"], True, "h", "custom_quantos")
    assert config["process_quantity_fields"][0]["quantity_field_key"] == "custom_quantos"
    _sync_multiply_group_rule_v1(config, "custom_nome", "Nome", ["custom_nome"], True, "h")
    assert config["process_quantity_fields"][0]["quantity_field_key"] == "custom_quantos"
    assert _normalize_process_quantity_rules(config["process_quantity_fields"])[0]["quantity_field_key"] == "custom_quantos"
    _sync_multiply_group_rule_v1(config, "custom_nome", "Nome", ["custom_nome"], True, "h", "")
    assert config["process_quantity_fields"][0]["quantity_field_key"] == ""
