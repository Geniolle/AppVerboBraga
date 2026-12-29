"""Livraria: compradores de outras entidades, nome e logotipo da loja.

Idempotente. Cada pessoa passa a ser entidade e pessoa; as que ja existem ficam com a entidade da loja.
Regras: docs/specs/livraria-entidades-v1.md.

Revision ID: livraria09
Revises: livraria08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria09"
down_revision = "livraria08"
branch_labels = None
depends_on = None

BUYERS, SETTINGS = "bookstore_buyer_entities", "bookstore_settings"
# Tabela, coluna nova, coluna da pessoa, ligacao a pessoa e se a pessoa pode faltar.
PEOPLE = (
    ("bookstore_sales", "customer_entity_id", "customer_member_id", "fk_bookstore_sales_customer", True),
    ("bookstore_checkins", "member_entity_id", "member_id", "fk_bookstore_checkins_member", True),
    ("bookstore_vouchers", "member_entity_id", "member_id", "fk_bookstore_vouchers_member", False),
    ("bookstore_points", "member_entity_id", "member_id", "fk_bookstore_points_member", False),
)
WALLETS = ("bookstore_vouchers", "bookstore_points")


def _run(command: str) -> None:
    op.execute(sa.text(command))


def upgrade() -> None:
    op.create_table(
        BUYERS,
        sa.Column("store_entity_id", sa.Integer(), nullable=False),
        sa.Column("buyer_entity_id", sa.Integer(), nullable=False),
        sa.CheckConstraint("store_entity_id <> buyer_entity_id", name="ck_bookstore_buyer_entities_other"),
        sa.ForeignKeyConstraint(["store_entity_id"], ["entities.id"]),
        sa.ForeignKeyConstraint(["buyer_entity_id"], ["entities.id"]),
        sa.PrimaryKeyConstraint("buyer_entity_id"),
        if_not_exists=True,
    )
    _run(f"ALTER TABLE {SETTINGS} ADD COLUMN IF NOT EXISTS store_name VARCHAR(80)")
    _run(f"ALTER TABLE {SETTINGS} ADD COLUMN IF NOT EXISTS logo_path VARCHAR(255)")
    for table, column, member, link, optional in PEOPLE:
        _run(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} INTEGER")
        _run(f"UPDATE {table} SET {column} = entity_id WHERE {member} IS NOT NULL AND {column} IS NULL")
        _run(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {link}")
        _run(f"ALTER TABLE {table} ADD CONSTRAINT {link} FOREIGN KEY ({column}, {member}) "
             "REFERENCES entity_members (entity_id, id)")
        if optional:
            _run(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS ck_{table}_person")
            _run(f"ALTER TABLE {table} ADD CONSTRAINT ck_{table}_person CHECK (({column} IS NULL) = ({member} IS NULL))")
        else:
            _run(f"ALTER TABLE {table} ALTER COLUMN {column} SET NOT NULL")
    for table in WALLETS:
        _run(f"DROP INDEX IF EXISTS ix_{table}_member")
        op.create_index(f"ix_{table}_member", table, ["entity_id", "member_entity_id", "member_id"])


def downgrade() -> None:
    # So volta atras se nenhuma pessoa for de outra entidade: a ligacao antiga recusa-as.
    for table in WALLETS:
        _run(f"DROP INDEX IF EXISTS ix_{table}_member")
        op.create_index(f"ix_{table}_member", table, ["entity_id", "member_id"])
    for table, column, member, link, _ in PEOPLE:
        _run(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {link}")
        _run(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS ck_{table}_person")
        _run(f"ALTER TABLE {table} ADD CONSTRAINT {link} FOREIGN KEY (entity_id, {member}) "
             "REFERENCES entity_members (entity_id, id)")
        _run(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")
    _run(f"ALTER TABLE {SETTINGS} DROP COLUMN IF EXISTS logo_path")
    _run(f"ALTER TABLE {SETTINGS} DROP COLUMN IF EXISTS store_name")
    _run(f"DROP TABLE IF EXISTS {BUYERS}")
