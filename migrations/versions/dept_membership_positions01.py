"""Posicoes (cargos do departamento) de cada pessoa em entity_department_memberships.

Lista JSON de nomes escolhidos dos cargos registados no departamento. So estrutura, sem dados.

Revision ID: dept_membership_positions01
Revises: agenda_mensagens01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision = "dept_membership_positions01"
down_revision = "agenda_mensagens01"
branch_labels = None
depends_on = None

TABLE = "entity_department_memberships"


def _has_column() -> bool:
    if context.is_offline_mode():
        return False
    return "positions" in {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}


def upgrade() -> None:
    if not _has_column():
        op.add_column(
            TABLE,
            sa.Column("positions", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True),
        )


def downgrade() -> None:
    op.drop_column(TABLE, "positions")
