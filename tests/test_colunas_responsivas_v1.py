from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "static" / "css" / "new_user" / "12_colunas_responsivas_v1.css"
TEMPLATE = ROOT / "templates" / "new_user.html"


def test_responsive_columns_css_is_loaded_last_in_new_user_template():
    html = TEMPLATE.read_text(encoding="utf-8")
    link = "12_colunas_responsivas_v1.css"
    assert link in html
    assert html.rfind(link) > html.rfind("11_process_lists_agenda.css")


def test_responsive_columns_css_covers_grid_and_column_classes_at_both_breakpoints():
    css = CSS.read_text(encoding="utf-8")
    assert "@media (max-width: 1100px)" in css
    assert "@media (max-width: 720px)" in css
    assert '.content [class*="grid"]' in css
    assert '.content [class*="columns"]' in css
    assert css.count("!important") >= 3


def test_sidebar_hidden_on_mobile_beats_modern_sidebar_display_flex():
    css = CSS.read_text(encoding="utf-8")
    assert ".layout > .sidebar" in css
    assert "display: none !important" in css
    assert "@media (max-width: 640px)" in css
    assert ".layout {\n    grid-template-columns: minmax(0, 1fr) !important;" in css


def test_support_link_banner_style_exists():
    css = CSS.read_text(encoding="utf-8")
    assert ".support-link-banner" in css
