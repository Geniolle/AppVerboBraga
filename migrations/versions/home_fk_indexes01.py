"""Indices em chaves estrangeiras usadas pelo Home (leitura de equipa e cargos).

So estrutura, sem dados. Cria apenas os indices que faltam; ja existentes ficam como estao.

Revision ID: home_fk_indexes01
Revises: mobile_sessions01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "home_fk_indexes01"
down_revision = "mobile_sessions01"
branch_labels = None
depends_on = None

# (tabela, nome do indice, colunas)
INDEXES = (
    ("entity_department_memberships", "ix_edm_entity_scale_link", ("entity_id", "scale_link_entity_member_id")),
    ("department_memberships", "ix_department_memberships_department", ("department_id",)),
    ("department_memberships", "ix_department_memberships_member_entity", ("member_entity_id",)),
    ("department_membership_roles", "ix_dmr_department_membership", ("department_membership_id",)),
)


def _existing(table: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    insp = sa.inspect(op.get_bind())
    if table not in insp.get_table_names():
        return set()
    return {ix["name"] for ix in insp.get_indexes(table)}


def upgrade() -> None:
    for table, name, columns in INDEXES:
        if name in _existing(table):
            continue
        op.create_index(name, table, list(columns))


def downgrade() -> None:
    for table, name, _columns in INDEXES:
        if name in _existing(table):
            op.drop_index(name, table_name=table)
