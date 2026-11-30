"""Marcas de acoes em falta por menu (navegacao sem recarregar)."""

from pathlib import Path


def test_menu_change_swaps_access_marks():
    # Mudar de menu sem recarregar troca as marcas access-no-<acao> pelas do novo menu.
    wiring = (Path(__file__).resolve().parents[1] / "static/js/new_user/10_runtime_wiring.js").read_text(encoding="utf-8")
    template = (Path(__file__).resolve().parents[1] / "templates/new_user.html").read_text(encoding="utf-8")
    assert "appgenesisApplyMenuAccessMarksV1(menuKey);" in wiring
    assert 'id="appgenesis-menu-missing-actions-v1"' in template
    assert 'id="appgenesis-menu-access-marks-v1"' in template
