"""Estado do registo acompanha o campo Estado (Ativo/Inativo) do formulario de processos da entidade."""

from __future__ import annotations

import pytest

from appgenesis.routes.profile.handlers.process_data import (
    _record_state_from_status_value_v1,
    _record_status_label_v1,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("Inativo", "inativo"), ("inativo", "inativo"), ("Ativo", "ativo"), ("active", "ativo"), ("", None), ("Outro", None)],
)
def test_status_value_maps_to_record_state(raw, expected):
    assert _record_state_from_status_value_v1(raw) == expected


def test_state_maps_back_to_field_label():
    assert _record_status_label_v1("inativo") == "Inativo"
    assert _record_status_label_v1("ativo") == "Ativo"
