"""Cartao 'Sessoes ativas' fica abaixo do cabecalho do processo, nunca antes dele."""

from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "static/js/modules/sidebar_sections_layout_v1.js").read_text(encoding="utf-8")


def test_active_sessions_card_goes_after_process_header():
    assert 'document.getElementById("menu-tabs-card")' in JS
    assert "anchor.insertBefore(card, headerEl.nextSibling);" in JS
    assert "anchor.insertBefore(card, anchor.firstChild);" in JS
