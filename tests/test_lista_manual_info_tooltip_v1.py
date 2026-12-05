"""Campo Lista manual no editor de campos adicionais: icone de informacao (padrao Fonte dos dados)."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_lista_manual_label_has_info_tooltip_like_fonte_dos_dados() -> None:
    text = (PROJECT_ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert 'aria-describedby="process-additional-field-editor-manual-items-info"' in text
    assert 'id="process-additional-field-editor-manual-items-info"' in text
    assert "As opções devem ser separadas por vírgula (,)." in text
