"""add departments.dynamic_values for configurable department fields

Revision ID: mtfase0_11
Revises: mtfase0_10
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "mtfase0_11"
down_revision = "mtfase0_10"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return column_name in {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    if not _has_column("departments", "dynamic_values"):
        op.add_column("departments", sa.Column("dynamic_values", sa.Text(), nullable=True))


def downgrade() -> None:
    if _has_column("departments", "dynamic_values"):
        op.drop_column("departments", "dynamic_values")
