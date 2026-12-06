"""Ocupacao da linha: Linha 1 a 10 gravada no campo; Padrao (vazio) nao grava nada.

Layout da grade (agrupamento sequencial) fica em static/js/new_user/06_dynamic_process_card.js;
aqui so garantimos que o valor sobrevive a normalizacao e que os spans fixos da Agenda saem do CSS.
"""

from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import (
    _normalize_row_size_v1,
    normalize_menu_process_additional_fields,
)

ROOT = Path(__file__).resolve().parents[1]


def test_row_size_accepts_1_to_10_and_rejects_everything_else():
    assert _normalize_row_size_v1({"row_size": 1}) == 1
    assert _normalize_row_size_v1({"row_size": "10"}) == 10
    assert _normalize_row_size_v1({"row_size": 0}) == 0
    assert _normalize_row_size_v1({"row_size": 11}) == 0
    assert _normalize_row_size_v1({"row_size": ""}) == 0
    assert _normalize_row_size_v1({"row_size": True}) == 0
    assert _normalize_row_size_v1({}) == 0


def test_row_size_is_kept_on_field_and_padrao_is_not_stored():
    fields = normalize_menu_process_additional_fields(
        [
            {"key": "data", "label": "Data", "field_type": "text", "row_size": 4},
            {"key": "nome", "label": "Nome", "field_type": "text", "row_size": ""},
        ]
    )
    by_key = {item["key"]: item for item in fields}
    assert by_key["custom_data"]["row_size"] == 4
    assert "row_size" not in by_key["custom_nome"]


def test_agenda_fixed_spans_removed_from_css():
    css = (ROOT / "static/css/new_user/11_process_lists_agenda.css").read_text(encoding="utf-8")
    assert 'data-menu-key="agenda"] .field[data-process-field-key=' not in css
    assert "custom_tipo_de_agendamento" not in css


def test_row_layout_scoped_to_process_forms():
    js = (ROOT / "static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "function applyProcessRowSizesV1(gridEl)" in js
    assert 'closest("#dynamic-process-card, .dynamic-process-inline-editor-row")' in js
    assert "PROCESS_ROW_DEFAULT_SIZE_V1 = 3" in js


def test_row_size_dropped_when_occupation_is_full_or_alone():
    fields = normalize_menu_process_additional_fields(
        [
            {"key": "linha", "label": "Linha", "field_type": "text", "occupation": "full", "row_size": 3},
            {"key": "sozinho", "label": "Sozinho", "field_type": "text", "occupation": "alone", "row_size": 2},
        ]
    )
    by_key = {item["key"]: item for item in fields}
    assert "row_size" not in by_key["custom_linha"]
    assert "row_size" not in by_key["custom_sozinho"]
