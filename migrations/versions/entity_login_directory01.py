"""Diretorio de acesso da entidade (login "@entidade"), unico e opcional.

So estrutura, sem dados: cada entidade define o seu na ficha.

Revision ID: entity_login_directory01
Revises: dept_membership_scale01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "entity_login_directory01"
down_revision = "dept_membership_scale01"
branch_labels = None
depends_on = None

TABLE = "entities"
COLUMN = "login_directory"
INDEX = "uq_entities_login_directory"


def _existing() -> tuple[bool, bool]:
    if context.is_offline_mode():
        return False, False
    inspector = sa.inspect(op.get_bind())
    return (
        COLUMN in {column["name"] for column in inspector.get_columns(TABLE)},
        INDEX in {index["name"] for index in inspector.get_indexes(TABLE)},
    )


def upgrade() -> None:
    has_column, has_index = _existing()
    if not has_column:
        op.add_column(TABLE, sa.Column(COLUMN, sa.String(length=30), nullable=True))
    if not has_index:
        op.create_index(INDEX, TABLE, [COLUMN], unique=True)


def downgrade() -> None:
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_column(TABLE, COLUMN)
