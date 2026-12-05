"""Editar processo mostra a entidade (Nº) para validacao visual."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_page_handler_sets_entity_number_label_for_settings_edit() -> None:
    text = (PROJECT_ROOT / "appgenesis" / "routes" / "profile" / "page_handler.py").read_text(encoding="utf-8")
    assert 'settings_edit_data["entity_number_label"] = (' in text
    assert 'f"Entidade Nº {selected_entity_number}"' in text


def test_template_renders_entity_number_label_in_editar_processo() -> None:
    text = (PROJECT_ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert "{{ settings_edit_data.entity_number_label }}" in text
    assert 'data-entity-number-label="1"' in text
