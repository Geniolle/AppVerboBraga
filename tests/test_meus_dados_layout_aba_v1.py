from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "static" / "js" / "new_user" / "06_dynamic_process_card.js"


def test_meus_dados_row_layout_counts_only_active_section():
    source = JS.read_text(encoding="utf-8")
    assert 'querySelector("[data-meu-perfil-section-input]")' in source
    assert 'getAttribute("data-profile-section-pane")' in source
    assert "pane === activeSection" in source
