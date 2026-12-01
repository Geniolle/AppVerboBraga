"""Ensaio: campos compactos e Estado logo apos o campo marcado com state_after (regra por campo)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_form_width_and_state_after_are_wired():
    meta = (ROOT / "static/js/new_user/02_menu_config.js").read_text(encoding="utf-8")
    card = (ROOT / "static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    css = (ROOT / "static/css/new_user/11_process_lists_agenda.css").read_text(encoding="utf-8")
    assert "formWidth: option.form_width" in meta and "stateAfter: Boolean(option.state_after)" in meta
    assert 'field.formWidth === "compact"' in card and "stateAnchorEl.after(stateFieldEl);" in card
    assert ".process-field-compact-v1" in css
