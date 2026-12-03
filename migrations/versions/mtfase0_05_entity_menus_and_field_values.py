"""Fase 0 multi-tenant: abas e campos por entidade (sem JSON).

Cria entity_menus, entity_menu_fields e entity_member_field_values. Aditiva e idempotente.
Nao move dados ainda: a migracao dos dados JSON e feita em passo proprio.

Revision ID: mtfase0_05
Revises: mtfase0_04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_05"
down_revision = "mtfase0_04"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return sa.inspect(op.get_bind()).has_table(table_name)


def _ts_columns() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    ]


def upgrade() -> None:
    if not _has_table("entity_menus"):
        op.create_table(
            "entity_menus",
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), primary_key=True),
            sa.Column("menu_key", sa.String(80), primary_key=True),
            sa.Column("label", sa.String(200), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            *_ts_columns(),
        )
    if not _has_table("entity_menu_fields"):
        op.create_table(
            "entity_menu_fields",
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), primary_key=True),
            sa.Column("menu_key", sa.String(80), primary_key=True),
            sa.Column("field_key", sa.String(80), primary_key=True),
            sa.Column("field_type", sa.String(20), nullable=False, server_default=sa.text("'text'")),
            sa.Column("label", sa.String(200), nullable=False, server_default=sa.text("''")),
            sa.Column("is_required", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.ForeignKeyConstraint(
                ["entity_id", "menu_key"], ["entity_menus.entity_id", "entity_menus.menu_key"], name="fk_emf_menu"
            ),
            sa.CheckConstraint(
                "field_type IN ('text','number','email','phone','date','flag','select','textarea','header')",
                name="ck_emf_type",
            ),
            *_ts_columns(),
        )
    if not _has_table("entity_member_field_values"):
        op.create_table(
            "entity_member_field_values",
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), primary_key=True),
            sa.Column("entity_member_id", sa.BigInteger(), primary_key=True),
            sa.Column("menu_key", sa.String(80), primary_key=True),
            sa.Column("field_key", sa.String(80), primary_key=True),
            sa.Column("value", sa.Text()),
            sa.ForeignKeyConstraint(
                ["entity_id", "entity_member_id"],
                ["entity_members.entity_id", "entity_members.id"],
                name="fk_emfv_member",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "menu_key", "field_key"],
                ["entity_menu_fields.entity_id", "entity_menu_fields.menu_key", "entity_menu_fields.field_key"],
                name="fk_emfv_field",
            ),
            *_ts_columns(),
        )
        op.create_index("ix_emfv_entity_field", "entity_member_field_values", ["entity_id", "menu_key", "field_key"])


def downgrade() -> None:
    op.drop_index("ix_emfv_entity_field", table_name="entity_member_field_values")
    op.drop_table("entity_member_field_values")
    op.drop_table("entity_menu_fields")
    op.drop_table("entity_menus")
