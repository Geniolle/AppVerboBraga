"""Fase 0 multi-tenant (fatia D): ponte entity_members.legacy_member_id -> members.id.

Aditiva e idempotente. Uma pessoa legada ligada a N entidades gera N linhas em
entity_members, todas com o mesmo legacy_member_id e entity_id distinto.

Revision ID: mtfase0_02
Revises: mtfase0_01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_02"
down_revision = "mtfase0_01"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return column_name in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table_name)}


def _has_unique(table_name: str, constraint_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return constraint_name in {
        c["name"] for c in sa.inspect(op.get_bind()).get_unique_constraints(table_name)
    }


def upgrade() -> None:
    if not _has_column("entity_members", "legacy_member_id"):
        op.add_column("entity_members", sa.Column("legacy_member_id", sa.BigInteger(), nullable=True))
    if not _has_unique("entity_members", "uq_entity_members_legacy"):
        op.create_unique_constraint(
            "uq_entity_members_legacy", "entity_members", ["entity_id", "legacy_member_id"]
        )


def downgrade() -> None:
    op.drop_constraint("uq_entity_members_legacy", "entity_members", type_="unique")
    op.drop_column("entity_members", "legacy_member_id")
