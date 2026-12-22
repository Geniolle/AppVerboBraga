"""drop members.profile_custom_fields (Meus dados e processos vivem em entity_members)

Revision ID: mtfase0_12
Revises: mtfase0_11
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "mtfase0_12"
down_revision = "mtfase0_11"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return column_name in {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    if not _has_column("members", "profile_custom_fields"):
        return
    # Falha fechada: so apaga a coluna se estiver vazia (os dados ja foram limpos em 2026-12-09).
    remaining = op.get_bind().execute(
        sa.text(
            "SELECT count(*) FROM members "
            "WHERE profile_custom_fields IS NOT NULL AND trim(profile_custom_fields) NOT IN ('', '{}')"
        )
    ).scalar()
    if remaining:
        raise RuntimeError(
            f"members.profile_custom_fields ainda tem dados em {remaining} linha(s); nada apagado."
        )
    op.drop_column("members", "profile_custom_fields")


def downgrade() -> None:
    if not _has_column("members", "profile_custom_fields"):
        op.add_column("members", sa.Column("profile_custom_fields", sa.Text(), nullable=True))
