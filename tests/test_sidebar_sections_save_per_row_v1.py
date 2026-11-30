"""Gravar sessoes nao copia a configuracao de um menu para outra linha com o mesmo menu_key.

Incidente 2026-11-27: duas linhas 'meu_perfil' (uma por entidade); a config quase vazia de
uma foi gravada nas duas e Meus dados perdeu abas e campos.
"""

import json

import sqlalchemy as sa
from sqlalchemy.orm import Session

from appgenesis.menu_settings import update_sidebar_sections_v2

RICH = {"sidebar_section": "geral", "visible_fields": ["custom_dados_pessoais", "nome"],
        "process_visible_field_rows": [{"key": "nome"}]}


def test_saving_sections_keeps_each_row_config():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text(
            "CREATE TABLE sidebar_menu_settings (id INTEGER PRIMARY KEY, entity_id INTEGER, menu_key TEXT,"
            " menu_label TEXT, is_active BOOLEAN, is_deleted BOOLEAN, menu_config TEXT)"
        ))
        conn.execute(sa.text("INSERT INTO sidebar_menu_settings VALUES (1, 1, 'administrativo', 'Administrativo', 1, 0, '{}')"))
        conn.execute(sa.text("INSERT INTO sidebar_menu_settings VALUES (4, 1, 'meu_perfil', 'Meus dados', 1, 0, :c)"),
                     {"c": json.dumps(RICH)})
        conn.execute(sa.text("INSERT INTO sidebar_menu_settings VALUES (79, 2, 'meu_perfil', 'Meus dados', 1, 0, :c)"),
                     {"c": json.dumps({"sidebar_section": "geral"})})
    with Session(engine) as session:
        ok, message = update_sidebar_sections_v2(
            session, [{"key": "geral", "label": "Geral", "visibility_scope_mode": "all"}]
        )
        assert ok, message
        rows = dict(session.execute(sa.text("SELECT id, menu_config FROM sidebar_menu_settings")).fetchall())
    rich_after = json.loads(rows[4])
    assert rich_after["visible_fields"] == RICH["visible_fields"]
    assert rich_after["process_visible_field_rows"] == RICH["process_visible_field_rows"]
    assert "visible_fields" not in json.loads(rows[79])
