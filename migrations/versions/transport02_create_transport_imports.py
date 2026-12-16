"""Transportes de configuracao (fase 2): importacoes de requests liberadas noutro ambiente.

Aditiva e idempotente.

Revision ID: transport02
Revises: transport01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "transport02"
down_revision = "transport01"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table("transport_imports"):
        return
    op.create_table(
        "transport_imports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_code", sa.String(12), nullable=False),
        sa.Column("source_environment", sa.String(20), nullable=False),
        sa.Column("description", sa.String(200), nullable=False, server_default=sa.text("''")),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pendente'")),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
        sa.Column("imported_by_user_id", sa.Integer(), nullable=False),
        sa.Column("imported_by_name", sa.String(150), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snapshot", sa.Text(), nullable=True),
        sa.Column("result", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("transport_imports")
