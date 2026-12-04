"""Titulo do card de registos segue o nome da aba (secao) selecionada."""

from __future__ import annotations

from pathlib import Path


def test_dynamic_card_titles_use_selected_tab_label():
    root = Path(__file__).resolve().parents[1] / "static" / "js" / "new_user"
    source = (root / "01_state.js").read_text(encoding="utf-8")
    assert 'const hasTabTitle = Boolean(resolvedSectionLabel) && resolvedSectionLabel !== "Campos";' in source
    assert "`${tabTitleNoun} ativos`" in source
    assert "`${tabTitleNoun} inativos`" in source
