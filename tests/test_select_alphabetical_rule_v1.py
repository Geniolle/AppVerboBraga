"""Regra global: listas <select> em ordem alfabetica A-Z (runtime em 16_ui_feedback.js)."""

from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "static/js/new_user/16_ui_feedback.js").read_text(encoding="utf-8")


def test_runtime_sorts_selects_and_keeps_placeholder_and_special_options_on_top():
    block = JS[JS.index("APPGENESIS_SELECT_ALPHABETICAL_V1_START"):JS.index("APPGENESIS_SELECT_ALPHABETICAL_V1_END")]
    assert 'new Intl.Collator("pt"' in block
    assert 'value === "" || value.startsWith("__")' in block
    assert "data-appgenesis-keep-order" in block
    assert "MutationObserver" in block

