"""linhas dos menus de sistema e cabecalhos das abas de Suporte por entidade

Revision ID: menusconfig01
Revises: dadosempresa01

Dados (nao estrutura): para cada entidade com menu administrativo, cria as linhas dos menus
de sistema que faltam (nome editavel em Definicoes > Menu) e acrescenta os cabecalhos das
abas de Suporte e os rotulos
dos campos da entidade onde a linha existe. Nunca altera nomes ja gravados. Downgrade nao remove dados.
"""
from __future__ import annotations

import json
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

from appgenesis.services.administrativo_seed_v1 import apply_administrativo_seed_v1, apply_suporte_seed_v1
from appgenesis.services.process_settings.normalizers import SIDEBAR_MENU_DEFAULTS

revision: str = "menusconfig01"
down_revision: Union[str, Sequence[str], None] = "dadosempresa01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    entity_ids = bind.execute(
        text("SELECT DISTINCT entity_id FROM sidebar_menu_settings WHERE menu_key = 'administrativo'")
    ).scalars().all()
    for entity_id in entity_ids:
        for item in SIDEBAR_MENU_DEFAULTS:
            exists = bind.execute(
                text("SELECT 1 FROM sidebar_menu_settings WHERE entity_id = :e AND menu_key = :k"),
                {"e": entity_id, "k": item["key"]},
            ).first()
            if exists is None:
                bind.execute(
                    text(
                        "INSERT INTO sidebar_menu_settings (entity_id, menu_key, menu_label, is_active, is_deleted) "
                        "VALUES (:e, :k, :label, true, false)"
                    ),
                    {"e": entity_id, "k": item["key"], "label": item["label"]},
                )

    _apply_to_rows(bind, "servicos_e_suporte", apply_suporte_seed_v1)
    # Acrescenta os rotulos dos campos da entidade a configuracao ja gravada.
    _apply_to_rows(bind, "administrativo", apply_administrativo_seed_v1)


def _apply_to_rows(bind, menu_key: str, apply_seed) -> None:
    rows = bind.execute(
        text("SELECT id, menu_config FROM sidebar_menu_settings WHERE menu_key = :k"), {"k": menu_key}
    ).fetchall()
    for row_id, raw in rows:
        if isinstance(raw, str):
            try:
                config = json.loads(raw) if raw.strip() else {}
            except ValueError:
                continue  # configuracao ilegivel: nao sobrescrever
        else:
            config = dict(raw or {})
        bind.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE id = :row_id"),
            {"config": json.dumps(apply_seed(config), ensure_ascii=False), "row_id": row_id},
        )


def downgrade() -> None:
    pass
