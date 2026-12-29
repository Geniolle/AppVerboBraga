"""Livraria: campanhas e pontos por livro.

Idempotente. Nenhuma venda existente muda, e quem ja tinha pontos por euro continua igual.
Regras: docs/specs/livraria-campanhas-v1.md.

Revision ID: livraria08
Revises: mobilepush01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria08"
down_revision = "mobilepush01"
branch_labels = None
depends_on = None

CAMPAIGNS, SETTINGS, LINES = "bookstore_campaigns", "bookstore_settings", "bookstore_sale_lines"
POINTS_CHECK = "ck_bookstore_settings_points"
VOUCHER_RULES = "voucher_points > 0 AND voucher_value > 0 AND voucher_minimum > voucher_value AND voucher_days > 0"


def _points_check(rule: str) -> None:
    op.execute(sa.text(f"ALTER TABLE {SETTINGS} DROP CONSTRAINT IF EXISTS {POINTS_CHECK}"))
    op.execute(sa.text(f"ALTER TABLE {SETTINGS} ADD CONSTRAINT {POINTS_CHECK} CHECK ({rule} AND {VOUCHER_RULES})"))


def upgrade() -> None:
    op.create_table(
        CAMPAIGNS,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("message", sa.String(300), nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("value", sa.Numeric(5, 2), nullable=True),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("only_checkin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('discount', 'points', 'notice')", name="ck_bookstore_campaigns_kind"),
        sa.CheckConstraint(
            "(kind = 'discount' AND value > 0 AND value < 100) OR (kind = 'points' AND value >= 2 AND value <= 10) "
            "OR (kind = 'notice' AND value IS NULL AND category_id IS NULL AND message IS NOT NULL)",
            name="ck_bookstore_campaigns_value",
        ),
        sa.CheckConstraint("ends_on >= starts_on", name="ck_bookstore_campaigns_dates"),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
        sa.ForeignKeyConstraint(
            ["entity_id", "category_id"], ["bookstore_lists.entity_id", "bookstore_lists.id"],
            name="fk_bookstore_campaigns_category",
        ),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_bookstore_campaigns_dates", CAMPAIGNS, ["entity_id", "ends_on"], if_not_exists=True)
    op.execute(sa.text(f"ALTER TABLE {SETTINGS} ADD COLUMN IF NOT EXISTS points_per_book INTEGER NOT NULL DEFAULT 0"))
    op.execute(sa.text(f"ALTER TABLE {LINES} ADD COLUMN IF NOT EXISTS campaign_name VARCHAR(80)"))
    _points_check("points_per_euro >= 0 AND points_per_book >= 0 AND points_per_euro + points_per_book > 0")


def downgrade() -> None:
    # A regra antiga exige pontos por euro.
    op.execute(sa.text(f"UPDATE {SETTINGS} SET points_per_euro = 1 WHERE points_per_euro = 0"))
    _points_check("points_per_euro > 0")
    op.execute(sa.text(f"ALTER TABLE {LINES} DROP COLUMN IF EXISTS campaign_name"))
    op.execute(sa.text(f"ALTER TABLE {SETTINGS} DROP COLUMN IF EXISTS points_per_book"))
    op.execute(sa.text(f"DROP TABLE IF EXISTS {CAMPAIGNS}"))
