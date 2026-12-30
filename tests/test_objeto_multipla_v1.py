"""Objeto de autorizacao: multi-selecao marcada por defeito; JS mostra so as opcoes da aba escolhida."""

from pathlib import Path

from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_TECHNICAL_FIELDS

ROOT = Path(__file__).resolve().parents[1]


def test_objeto_is_multi_and_checked_by_default():
    f = next(x for x in AUTHORIZATION_PROFILE_TECHNICAL_FIELDS if x.key == "objeto")
    assert f.multiple is True and f.default_all is True and f.depends_on_input == "auth_profile_tab_origin"


def test_js_shows_only_tab_options_and_checks_them():
    js = (ROOT / "static/js/modules/auth_profile_menu_origin_filter_v1.js").read_text(encoding="utf-8")
    assert "applyDependentMultiV3(wrapEl, true)" in js and 'indexOf(parentValue)' in js
    # O reset so acontece quando a aba muda (nao na cascata de carregamento).
    assert 'data-last-parent' in js and 'parentChanged' in js
