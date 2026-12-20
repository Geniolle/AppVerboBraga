"""Configuração de envio WhatsApp isolada por entidade."""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "whatsapp01"
down_revision = "transport03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_entity_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("graph_api_version", sa.String(length=20), nullable=False, server_default=""),
        sa.Column("phone_number_id", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("access_token_ciphertext", sa.Text(), nullable=False, server_default=""),
        sa.Column("test_recipient_phone", sa.String(length=30), nullable=False, server_default=""),
        sa.Column("template_name", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("template_language", sa.String(length=20), nullable=False, server_default=""),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.UniqueConstraint("entity_id", name="uq_whatsapp_entity_settings_entity"),
    )


def downgrade() -> None:
    op.drop_table("whatsapp_entity_settings")
