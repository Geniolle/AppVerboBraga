"""Fase 0 multi-tenant (fatia D): dados pessoais por entidade em entity_members.

Espelha as colunas pessoais de members para entity_members (uma pessoa por entidade).
Aditiva e idempotente: so adiciona colunas que nao existem. Nao copia dados
(o preenchimento e feito por backfill separado, com backup).

Revision ID: mtfase0_03
Revises: mtfase0_02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_03"
down_revision = "mtfase0_02"
branch_labels = None
depends_on = None

# (nome, tipo, nullable, server_default_sql)
PERSONAL_COLUMNS = [
        ("gender", sa.String(20), True, None),
        ("birth_date", sa.Date(), True, None),
        ("country", sa.String(120), True, None),
        ("secondary_phone", sa.String(30), True, None),
        ("address", sa.String(255), True, None),
        ("city", sa.String(120), True, None),
        ("freguesia", sa.String(120), True, None),
        ("postal_code", sa.String(30), True, None),
        ("whatsapp_verification_status", sa.String(20), False, "'unknown'"),
        ("whatsapp_notice_opt_in", sa.Boolean(), False, 'false'),
        ("whatsapp_last_check_at", sa.DateTime(timezone=True), True, None),
        ("whatsapp_last_error", sa.Text(), True, None),
        ("whatsapp_last_wa_id", sa.String(64), True, None),
        ("whatsapp_last_message_id", sa.String(128), True, None),
        ("training_discipulado_verbo_vida", sa.Boolean(), False, 'false'),
        ("training_ebvv", sa.Boolean(), False, 'false'),
        ("training_rhema", sa.Boolean(), False, 'false'),
        ("training_escola_ministerial", sa.Boolean(), False, 'false'),
        ("training_escola_missoes", sa.Boolean(), False, 'false'),
        ("training_outros", sa.String(255), True, None),
        ("marital_status", sa.String(50), True, None),
        ("baptism_date", sa.Date(), True, None),
        ("photo_url", sa.Text(), True, None),
        ("notes", sa.Text(), True, None),
        ("spouse_name", sa.String(200), True, None),
        ("children", sa.Text(), True, None),
        ("household", sa.Text(), True, None),
        ("profession", sa.String(120), True, None),
        ("identification_document", sa.String(100), True, None),
        ("tax_number", sa.String(50), True, None),
        ("member_status", sa.String(20), False, "'active'"),
        ("is_collaborator", sa.Boolean(), False, 'false'),
        ("first_collaboration_date", sa.Date(), True, None),
]


def _existing_columns() -> set[str]:
    if context.is_offline_mode():
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("entity_members")}


def upgrade() -> None:
    existing = _existing_columns()
    for name, column_type, nullable, default in PERSONAL_COLUMNS:
        if name in existing:
            continue
        server_default = sa.text(default) if default else None
        op.add_column(
            "entity_members",
            sa.Column(name, column_type, nullable=nullable, server_default=server_default),
        )


def downgrade() -> None:
    for name, _column_type, _nullable, _default in reversed(PERSONAL_COLUMNS):
        op.drop_column("entity_members", name)
