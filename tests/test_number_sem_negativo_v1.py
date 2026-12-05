"""Campos numericos de processo nao aceitam valor negativo (cliente e servidor)."""

from new_user_js_source import read_new_user_js
from appgenesis.routes.profile.handlers.process_data import _is_negative_number_v1


def test_server_rejects_negative_numbers() -> None:
    assert _is_negative_number_v1("-1") is True
    assert _is_negative_number_v1("-0.5") is True
    assert _is_negative_number_v1("-2,5") is True


def test_server_accepts_zero_positive_and_non_numeric() -> None:
    assert _is_negative_number_v1("0") is False
    assert _is_negative_number_v1("3") is False
    assert _is_negative_number_v1("2,5") is False
    assert _is_negative_number_v1("") is False
    assert _is_negative_number_v1("abc") is False


def test_number_input_has_min_zero_in_card_render() -> None:
    script_text = read_new_user_js()
    assert 'inputEl.min = "0";' in script_text
