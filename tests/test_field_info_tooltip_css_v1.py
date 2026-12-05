from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "static" / "css" / "modules" / "field_info_tooltip_v1.css"


def test_trigger_hover_keeps_transparent_background_over_global_button_hover():
    css = CSS.read_text(encoding="utf-8")
    assert "button.field-info-trigger-v1:hover" in css
    block = css.split("button.field-info-trigger-v1:hover", 1)[1].split("}", 1)[0]
    assert "background: transparent" in block


def test_panel_wraps_text_inside_box_even_inside_label_nowrap():
    css = CSS.read_text(encoding="utf-8")
    block = css.split(".field-info-panel-v1 {", 1)[1].split("}", 1)[0]
    assert "white-space: normal" in block
