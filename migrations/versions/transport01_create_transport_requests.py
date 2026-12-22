"""Transportes de configuracao (fase 1): requests, objetos e request atual por utilizador.

Aditiva e idempotente. A numeracao usa support_ticket_counters (chave transport_<ambiente>).

Revision ID: transport01
Revises: dept_membership_fields_entity02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "transport01"
down_revision = "dept_membership_fields_entity02"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("support_ticket_counters"):
        op.create_table(
            "support_ticket_counters",
            sa.Column("key", sa.String(20), primary_key=True),
            sa.Column("last_value", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        )
    if not _has_table("transport_requests"):
        op.create_table(
            "transport_requests",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("code", sa.String(12), nullable=False, unique=True),
            sa.Column("environment", sa.String(20), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("description", sa.String(200), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'aberta'")),
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
            sa.Column("entity_number", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=False),
            sa.Column("created_by_name", sa.String(150), nullable=False, server_default=sa.text("''")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("released_by_user_id", sa.Integer(), nullable=True),
            sa.Column("released_by_name", sa.String(150), nullable=True),
        )
    if not _has_table("transport_request_objects"):
        op.create_table(
            "transport_request_objects",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "request_id",
                sa.Integer(),
                sa.ForeignKey("transport_requests.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("object_type", sa.String(40), nullable=False),
            sa.Column("object_key", sa.String(200), nullable=False),
            sa.Column("owner_entity_number", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("label", sa.String(200), nullable=False, server_default=sa.text("''")),
            sa.Column("change_count", sa.Integer(), nullable=False, server_default=sa.text("1")),
            sa.Column("first_changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("last_changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("last_changed_by_user_id", sa.Integer(), nullable=True),
            sa.Column("payload", sa.Text(), nullable=True),
            sa.UniqueConstraint(
                "request_id", "object_type", "object_key", "owner_entity_number",
                name="uq_transport_request_objects_object",
            ),
        )
    if not _has_table("transport_current_requests"):
        op.create_table(
            "transport_current_requests",
            sa.Column("user_id", sa.Integer(), primary_key=True),
            sa.Column(
                "request_id",
                sa.Integer(),
                sa.ForeignKey("transport_requests.id", ondelete="CASCADE"),
                nullable=False,
            ),
        )


def downgrade() -> None:
    op.drop_table("transport_current_requests")
    op.drop_table("transport_request_objects")
    op.drop_table("transport_requests")
