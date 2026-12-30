"""Ausências: permitir eliminar registos ativos até a data passar (opção de Registos vencidos).

Revision ID: eliminarvencer01
Revises: modulos_cantina_tes01
"""
from __future__ import annotations

import json

from alembic import op
from sqlalchemy import text

revision = "eliminarvencer01"
down_revision = "modulos_cantina_tes01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        text("SELECT id, menu_config FROM sidebar_menu_settings WHERE lower(trim(menu_key)) = 'ausencias'")
    ).fetchall()
    for row_id, raw_config in rows:
        try:
            config = json.loads(raw_config or "{}")
        except ValueError:
            continue
        # Sem campo de data não há regra: a opção não teria efeito.
        if not isinstance(config, dict) or not config.get("expiry_date_field"):
            continue
        config["expiry_delete_active"] = True
        bind.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE id = :row_id"),
            {"config": json.dumps(config, ensure_ascii=False), "row_id": row_id},
        )


def downgrade() -> None:
    # Configuração editável: não remover o que o administrador já possa ter alterado.
    pass
