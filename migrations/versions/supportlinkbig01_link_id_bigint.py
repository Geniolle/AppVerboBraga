"""support_entity_link_events.link_id passa a BIGINT, como a chave que referencia.

Revision ID: supportlinkbig01
Revises: eliminarvencer01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "supportlinkbig01"
down_revision = "eliminarvencer01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite: INTEGER ja guarda 64 bits e nao aceita ALTER COLUMN.
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("support_entity_link_events", "link_id", existing_type=sa.Integer(), type_=sa.BigInteger())


def downgrade() -> None:
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("support_entity_link_events", "link_id", existing_type=sa.BigInteger(), type_=sa.Integer())
