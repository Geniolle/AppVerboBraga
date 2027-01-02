"""Valores com que comeca um registo no Scanner de Mercadorias.

Aditiva e idempotente: tres colunas em supplies_settings. Modelo e regras: docs/specs/mercadorias-v1.md.

Revision ID: mercadorias02
Revises: mercadorias01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mercadorias02"
down_revision = "mercadorias01"
branch_labels = None
depends_on = None

TABLE = "supplies_settings"
CHECK = "ck_supplies_settings_scan_origin"


def _columns() -> set[str]:
    if context.is_offline_mode():
        return set()
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}


def upgrade() -> None:
    existing = _columns()
    with op.batch_alter_table(TABLE) as batch:
        if "scan_origin" not in existing:
            batch.add_column(sa.Column(
                "scan_origin", sa.String(length=20), server_default=sa.text("'donation'"), nullable=False))
            batch.create_check_constraint(CHECK, "scan_origin IN ('purchase', 'donation')")
        for name in ("scan_reason_id", "scan_department_id"):
            if name not in existing:
                batch.add_column(sa.Column(name, sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_constraint(CHECK, type_="check")
        for name in ("scan_department_id", "scan_reason_id", "scan_origin"):
            batch.drop_column(name)
