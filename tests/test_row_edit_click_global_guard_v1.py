"""Clique na linha de subprocesso com data-row-edit-href: so o handler da macro navega.

Sem esta guarda, o handler global de 16_ui_feedback.js clica no link Editar (#hash),
o scrollIntoView da activateMenuTarget faz a linha subir.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "static/js/new_user/16_ui_feedback.js").read_text(encoding="utf-8")


def test_global_row_click_skips_rows_with_row_edit_href():
    guard = "if (!row || row.dataset.recordId || row.dataset.rowEditHref) {"
    assert guard in JS


def test_macro_row_click_handler_still_navigates_with_row_edit_href():
    macro = (ROOT / "templates/macros/admin_subprocess.html").read_text(encoding="utf-8")
    assert 'tr[data-row-edit-href]' in macro
    assert "window.location.href = row.dataset.rowEditHref;" in macro
