"""Disponibilidade e ligacao de escala por linha de departamento (entity_department_memberships).

Copia os valores de entity_members.profile_custom_fields (custom_disponibilidade_mensal e
custom_ligacao_de_escala) para cada linha ativa da pessoa. A ligacao (nome) resolve-se para o
entity_member da mesma entidade; sem correspondencia fica vazia. Nao apaga as chaves JSON (rollback).

Revision ID: dept_membership_fields_entity02
Revises: dept_memberships_entity01
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import context, op

revision = "dept_membership_fields_entity02"
down_revision = "dept_memberships_entity01"
branch_labels = None
depends_on = None

AVAILABILITY_KEY = "custom_disponibilidade_mensal"
SCALE_LINK_KEY = "custom_ligacao_de_escala"


def _has_column(table_name: str, column_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return column_name in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table_name)}


def upgrade() -> None:
    if not _has_column("entity_department_memberships", "availability"):
        op.add_column("entity_department_memberships", sa.Column("availability", sa.String(120), nullable=True))
    if not _has_column("entity_department_memberships", "scale_link_entity_member_id"):
        op.add_column(
            "entity_department_memberships",
            sa.Column("scale_link_entity_member_id", sa.BigInteger(), nullable=True),
        )
        op.create_foreign_key(
            "fk_edm_scale_link",
            "entity_department_memberships",
            "entity_members",
            ["entity_id", "scale_link_entity_member_id"],
            ["entity_id", "id"],
        )

    if context.is_offline_mode():
        return
    bind = op.get_bind()
    members = bind.execute(
        sa.text("SELECT entity_id, id, full_name, profile_custom_fields FROM entity_members")
    ).mappings().all()
    names: dict[tuple[int, str], int] = {}
    for row in members:
        key = (int(row["entity_id"]), str(row["full_name"] or "").strip().lower())
        names.setdefault(key, int(row["id"]))

    for row in members:
        raw = row["profile_custom_fields"]
        fields = json.loads(raw) if isinstance(raw, str) and raw else (raw or {})
        availability = str(fields.get(AVAILABILITY_KEY) or "").strip() or None
        link_name = str(fields.get(SCALE_LINK_KEY) or "").strip()
        link_id = names.get((int(row["entity_id"]), link_name.lower())) if link_name else None
        if link_name and link_id is None:
            print(f"[entity02] ligacao sem correspondencia: entity {row['entity_id']} member {row['id']} -> {link_name}")
        if not availability and link_id is None:
            continue
        bind.execute(
            sa.text(
                """
                UPDATE entity_department_memberships
                SET availability = COALESCE(:availability, availability),
                    scale_link_entity_member_id = COALESCE(:link_id, scale_link_entity_member_id)
                WHERE entity_id = :entity_id AND entity_member_id = :member_id AND is_active
                """
            ),
            {
                "availability": availability,
                "link_id": link_id,
                "entity_id": int(row["entity_id"]),
                "member_id": int(row["id"]),
            },
        )


def downgrade() -> None:
    op.drop_constraint("fk_edm_scale_link", "entity_department_memberships", type_="foreignkey")
    op.drop_column("entity_department_memberships", "scale_link_entity_member_id")
    op.drop_column("entity_department_memberships", "availability")
