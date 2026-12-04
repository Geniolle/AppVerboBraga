"""Campo numero com auto_fill 'entidade_logada': preenchido com o Nº da entidade logada, so leitura."""

from __future__ import annotations

from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import (
    AUTO_FILL_LOGGED_ENTITY_V1,
    normalize_menu_process_additional_fields,
)


def test_number_field_keeps_entidade_logada_auto_fill():
    rows = normalize_menu_process_additional_fields(
        [{"key": "custom_n_da_entidade", "label": "Nº da entidade", "field_type": "number", "auto_fill": "entidade_logada"}]
    )
    assert rows[0]["auto_fill"] == AUTO_FILL_LOGGED_ENTITY_V1


def test_auto_fill_entidade_logada_ignored_for_other_types():
    rows = normalize_menu_process_additional_fields(
        [{"key": "custom_x", "label": "X", "field_type": "text", "auto_fill": "entidade_logada"}]
    )
    assert "auto_fill" not in rows[0]


def test_front_end_fills_entity_number_from_marker():
    root = Path(__file__).resolve().parents[1]
    js = (root / "static" / "js" / "new_user" / "04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert 'entidade_logada: entityNumber' in js
    assert '[data-auto-fill="entidade_logada"]' in js
    template = (root / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert 'data-entity-number="{{ current_entity_number' in template
