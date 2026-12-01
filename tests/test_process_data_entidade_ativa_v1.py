"""Gravar processo: a configuracao do menu vem da entidade atual (senao 'Processo nao encontrado' para o legado)."""

from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "appgenesis/routes/profile/handlers/process_data.py").read_text(encoding="utf-8")


def test_process_save_loads_menu_settings_for_active_entity():
    assert "get_sidebar_menu_settings(\n            session,\n            active_entity_id=get_session_entity_id(request)," in SRC
