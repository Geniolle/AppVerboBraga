"""Livraria: check-in por QR, pontos e vouchers.

Idempotente. Nenhuma venda existente muda: ficam sem check-in e com zero pontos.
Regras: docs/specs/livraria-pontos-v1.md.

Revision ID: livraria07
Revises: livraria06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria07"
down_revision = "livraria06"
branch_labels = None
depends_on = None

CHECKINS, VOUCHERS, POINTS = "bookstore_checkins", "bookstore_vouchers", "bookstore_points"
SETTINGS, SALES, LINES = "bookstore_settings", "bookstore_sales", "bookstore_sale_lines"
COLUMNS = (
    (SETTINGS, "points_enabled", "BOOLEAN NOT NULL DEFAULT false"),
    (SETTINGS, "points_per_euro", "INTEGER NOT NULL DEFAULT 1"),
    (SETTINGS, "voucher_points", "INTEGER NOT NULL DEFAULT 100"),
    (SETTINGS, "voucher_value", "NUMERIC(10, 2) NOT NULL DEFAULT 5"),
    (SETTINGS, "voucher_minimum", "NUMERIC(10, 2) NOT NULL DEFAULT 10"),
    (SETTINGS, "voucher_days", "INTEGER NOT NULL DEFAULT 90"),
    (SALES, "checkin_id", "INTEGER"),
    (SALES, "voucher_id", "INTEGER"),
    (SALES, "points", "INTEGER NOT NULL DEFAULT 0"),
    (LINES, "voucher_amount", "NUMERIC(10, 2) NOT NULL DEFAULT 0"),
)
CONSTRAINTS = (
    (SETTINGS, "ck_bookstore_settings_points",
     "CHECK (points_per_euro > 0 AND voucher_points > 0 AND voucher_value > 0 AND voucher_minimum > voucher_value "
     "AND voucher_days > 0)"),
    (SALES, "ck_bookstore_sales_points", "CHECK (points >= 0)"),
    (SALES, "uq_bookstore_sales_checkin", "UNIQUE (entity_id, checkin_id)"),
    (SALES, "fk_bookstore_sales_checkin",
     f"FOREIGN KEY (entity_id, checkin_id) REFERENCES {CHECKINS} (entity_id, id)"),
    (SALES, "fk_bookstore_sales_voucher",
     f"FOREIGN KEY (entity_id, voucher_id) REFERENCES {VOUCHERS} (entity_id, id)"),
    (LINES, "ck_bookstore_sale_lines_voucher", "CHECK (voucher_amount >= 0 AND voucher_amount <= discount_amount)"),
)


def _drop_constraint(table: str, name: str) -> None:
    op.execute(sa.text(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}"))


def _entity_fk(column: str, table: str, name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["entity_id", column], [f"{table}.entity_id", f"{table}.id"], name=name)


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        CHECKINS,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("created_by_name", sa.String(150), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("member_id", sa.BigInteger(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(member_id IS NULL) = (claimed_at IS NULL)", name="ck_bookstore_checkins_claimed"),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
        _entity_fk("member_id", "entity_members", "fk_bookstore_checkins_member"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_checkins_entity_id"),
        sa.UniqueConstraint("token_hash", name="uq_bookstore_checkins_token"),
        if_not_exists=True,
    )
    op.create_table(
        VOUCHERS,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.BigInteger(), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("minimum", sa.Numeric(10, 2), nullable=False),
        _now("issued_at"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("points > 0 AND amount > 0 AND minimum > amount", name="ck_bookstore_vouchers_values"),
        sa.CheckConstraint("used_at IS NULL OR cancelled_at IS NULL", name="ck_bookstore_vouchers_state"),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
        _entity_fk("member_id", "entity_members", "fk_bookstore_vouchers_member"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_vouchers_entity_id"),
        sa.UniqueConstraint("entity_id", "number", name="uq_bookstore_vouchers_number"),
        if_not_exists=True,
    )
    op.create_table(
        POINTS,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("sale_id", sa.Integer(), nullable=True),
        sa.Column("voucher_id", sa.Integer(), nullable=True),
        _now("created_at"),
        sa.CheckConstraint("kind IN ('earn', 'earn_void', 'voucher', 'voucher_void')", name="ck_bookstore_points_kind"),
        sa.CheckConstraint(
            "(kind IN ('earn', 'voucher_void') AND points > 0) OR (kind IN ('earn_void', 'voucher') AND points < 0)",
            name="ck_bookstore_points_sign",
        ),
        sa.CheckConstraint(
            "(kind IN ('earn', 'earn_void') AND sale_id IS NOT NULL AND voucher_id IS NULL) "
            "OR (kind IN ('voucher', 'voucher_void') AND voucher_id IS NOT NULL AND sale_id IS NULL)",
            name="ck_bookstore_points_origin",
        ),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
        _entity_fk("member_id", "entity_members", "fk_bookstore_points_member"),
        _entity_fk("sale_id", SALES, "fk_bookstore_points_sale"),
        _entity_fk("voucher_id", VOUCHERS, "fk_bookstore_points_voucher"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entity_id", "sale_id", "kind", name="uq_bookstore_points_sale"),
        sa.UniqueConstraint("entity_id", "voucher_id", "kind", name="uq_bookstore_points_voucher"),
        if_not_exists=True,
    )
    op.create_index("ix_bookstore_vouchers_member", VOUCHERS, ["entity_id", "member_id"], if_not_exists=True)
    op.create_index("ix_bookstore_points_member", POINTS, ["entity_id", "member_id"], if_not_exists=True)
    for table, name, kind in COLUMNS:
        op.execute(sa.text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {kind}"))
    for table, name, rule in CONSTRAINTS:
        _drop_constraint(table, name)
        op.execute(sa.text(f"ALTER TABLE {table} ADD CONSTRAINT {name} {rule}"))


def downgrade() -> None:
    for table, name, _ in reversed(CONSTRAINTS):
        _drop_constraint(table, name)
    for table, name, _ in reversed(COLUMNS):
        op.execute(sa.text(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {name}"))
    for table in (POINTS, VOUCHERS, CHECKINS):
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table}"))
