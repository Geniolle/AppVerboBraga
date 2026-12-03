"""Fase 0 multi-tenant (fase F): mesmo email em entidades diferentes = linhas diferentes.

Remove a unicidade global de members.email e users.login_email (legado). A unicidade
passa a ser por entidade em entity_users (uq_entity_users_login). Mantem indice de busca.
Idempotente.

Revision ID: mtfase0_04
Revises: mtfase0_03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_04"
down_revision = "mtfase0_03"
branch_labels = None
depends_on = None


def _unique_names(table_name: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_unique_constraints(table_name)}


def _index_names(table_name: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table_name)}


def upgrade() -> None:
    for table, unique_name, index_name, column in (
        ("members", "members_email_key", "ix_members_email", "email"),
        ("users", "users_login_email_key", "ix_users_login_email", "login_email"),
    ):
        if unique_name in _unique_names(table):
            op.drop_constraint(unique_name, table, type_="unique")
        if index_name not in _index_names(table):
            op.create_index(index_name, table, [column])


def downgrade() -> None:
    op.drop_index("ix_users_login_email", table_name="users")
    op.drop_index("ix_members_email", table_name="members")
    op.create_unique_constraint("users_login_email_key", "users", ["login_email"])
    op.create_unique_constraint("members_email_key", "members", ["email"])
