"""Catalogo de icones Lucide do menu lateral: sugestao por tema e render."""

from pathlib import Path

from appgenesis.services.sidebar_icon_catalog import (
    ICON_CATALOG,
    sidebar_icon_custom_svg,
    sugerir_icone_por_tema,
)

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "new_user.html"


def test_sugestao_por_tema():
    assert sugerir_icone_por_tema("Reporte Infantil") == "baby"
    assert sugerir_icone_por_tema("Ensaio") == "music"
    assert sugerir_icone_por_tema("Tesouraria") == "wallet"
    assert sugerir_icone_por_tema("Xyz sem tema") == ""


def test_sugestao_ignora_acentos_e_caixa():
    assert sugerir_icone_por_tema("MÚSICAS") == "music"
    assert sugerir_icone_por_tema("Doação") == "heart-handshake"


def test_render_icone_catalogo():
    html = str(sidebar_icon_custom_svg("church"))
    assert html.startswith('<svg class="sidebar-icon-svg"')
    assert 'stroke="currentColor"' in html


def test_chave_desconhecida_sem_icone():
    assert sidebar_icon_custom_svg("nao-existe") is None
    assert sidebar_icon_custom_svg("") is None
    assert sidebar_icon_custom_svg(None) is None


def test_catalogo_tem_rotulos_e_svg():
    for key, entry in ICON_CATALOG.items():
        assert entry["label"], key
        assert entry["svg"], key


def test_sessao_tem_campo_icone():
    html = TEMPLATE.read_text(encoding="utf-8")
    start = html.index('action="/settings/menu/session"')
    end = html.index("</form>", start)
    form = html[start:end]
    assert 'name="menu_icon"' in form
