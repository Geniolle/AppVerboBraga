"""Seed idempotente da aba Mensagens e do departamento-alvo da Agenda.

Revision ID: agenda_mensagens01
Revises: transport03
"""
from __future__ import annotations

import json

from alembic import op
from sqlalchemy import text

from appgenesis.services.administrativo_seed_v1 import (
    apply_agenda_department_target_seed_v1,
    apply_sessoes_seed_v1,
)

revision = "agenda_mensagens01"
down_revision = "transport03"
branch_labels = None
depends_on = None


def _read_config(raw_config):
    if isinstance(raw_config, str):
        try:
            value = json.loads(raw_config) if raw_config.strip() else {}
        except ValueError:
            value = {}
    else:
        value = dict(raw_config or {})
    return value if isinstance(value, dict) else {}


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        text(
            "SELECT id, menu_key, menu_config FROM sidebar_menu_settings "
            "WHERE menu_key IN ('sessoes', 'agenda')"
        )
    ).fetchall()
    for row_id, menu_key, raw_config in rows:
        config = _read_config(raw_config)
        if menu_key == "sessoes":
            updated = apply_sessoes_seed_v1(config)
        else:
            updated = apply_agenda_department_target_seed_v1(config)
        bind.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE id = :row_id"),
            {"config": json.dumps(updated, ensure_ascii=False), "row_id": row_id},
        )


def downgrade() -> None:
    # Configuração editável: não remover dados que o administrador já possa ter alterado.
    pass
