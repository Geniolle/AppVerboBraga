"""seed editavel do menu administrativo: cabecalhos de aba e configuracao de Dados da empresa

Revision ID: dadosempresa01
Revises: auth_attempt_buckets01

Dados (nao estrutura): para cada linha do menu administrativo, acrescenta os cabecalhos
de aba que faltam e a configuracao dados_empresa_config quando ainda nao existe.
Nao altera cabecalhos nem configuracao ja gravados. Downgrade nao remove dados.
"""
from __future__ import annotations

import json
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

from appgenesis.services.administrativo_seed_v1 import (
    SESSOES_SEED_MENU_LABEL_V1,
    apply_administrativo_seed_v1,
    apply_sessoes_seed_v1,
)

revision: str = "dadosempresa01"
down_revision: Union[str, Sequence[str], None] = "auth_attempt_buckets01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        text("SELECT id, menu_config FROM sidebar_menu_settings WHERE menu_key = 'administrativo'")
    ).fetchall()
    for row_id, raw_config in rows:
        if isinstance(raw_config, str):
            try:
                config = json.loads(raw_config) if raw_config.strip() else {}
            except ValueError:
                config = {}
        else:
            config = dict(raw_config or {})
        updated = apply_administrativo_seed_v1(config if isinstance(config, dict) else {})
        bind.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE id = :row_id"),
            {"config": json.dumps(updated, ensure_ascii=False), "row_id": row_id},
        )
    _seed_sessoes_v1(bind)


def _seed_sessoes_v1(bind) -> None:
    # Definicoes (menu sessoes): cria linha por entidade que tem menu administrativo, ou acrescenta cabecalhos.
    entity_rows = bind.execute(
        text("SELECT entity_id FROM sidebar_menu_settings WHERE menu_key = 'administrativo'")
    ).fetchall()
    for (entity_id,) in entity_rows:
        row = bind.execute(
            text("SELECT id, menu_config FROM sidebar_menu_settings WHERE entity_id = :e AND menu_key = 'sessoes'"),
            {"e": entity_id},
        ).fetchone()
        if row is None:
            config = apply_sessoes_seed_v1({})
            bind.execute(
                text(
                    "INSERT INTO sidebar_menu_settings (entity_id, menu_key, menu_label, is_active, is_deleted, menu_config) "
                    "VALUES (:e, 'sessoes', :label, true, false, :config)"
                ),
                {"e": entity_id, "label": SESSOES_SEED_MENU_LABEL_V1, "config": json.dumps(config, ensure_ascii=False)},
            )
            continue
        raw = row[1]
        config = json.loads(raw) if isinstance(raw, str) and raw.strip() else dict(raw or {})
        bind.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE id = :row_id"),
            {"config": json.dumps(apply_sessoes_seed_v1(config if isinstance(config, dict) else {}), ensure_ascii=False), "row_id": row[0]},
        )


def downgrade() -> None:
    # Seed de dados: nada a reverter sem perder configuracao editada pelo administrador.
    pass
