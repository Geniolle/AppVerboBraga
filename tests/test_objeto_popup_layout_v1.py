from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_popup_usa_tres_colunas_sem_largura_minima_fixa():
    css = (ROOT / "static/css/modules/admin_subprocesses_v1.css").read_text(encoding="utf-8")
    block = css.split(".admin-object-levels-panel-v1 {", 1)[1].split("}", 1)[0]
    assert "min-width: 0" in block
    assert "480px" not in block
    assert "grid-template-columns: minmax(96px, 1fr) 76px 76px" in css
    assert "grid-template-columns: minmax(80px, 1fr) repeat(2, minmax(64px, 72px))" in css


def test_popup_calcula_largura_pelo_conteudo_e_ajusta_ao_viewport():
    js = (ROOT / "static/js/new_user/16_ui_feedback.js").read_text(encoding="utf-8")
    assert "function positionMultiDropdownPanelV3(" in js
    assert 'panelEl.style.width = "max-content"' in js
    assert "const naturalWidth = panelEl.getBoundingClientRect().width" in js
    assert "Math.max(triggerRect.width, naturalWidth), viewportWidth - 16" in js
    assert "positionMultiDropdownPanelV3(panelEl, triggerEl)" in js
