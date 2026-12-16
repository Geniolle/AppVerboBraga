"""Eliminar registo da lista de processo usa confirmacao da propria pagina, nao window.confirm."""

from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "static/js/new_user/04_dynamic_process_lists.js"


def test_delete_paths_use_in_page_confirm():
    source = SOURCE.read_text(encoding="utf-8")
    assert "window.confirm" not in source
    assert source.count("await confirmDynamicProcessDeleteV1(") == 2
    assert "function confirmDynamicProcessDeleteV1(" in source
