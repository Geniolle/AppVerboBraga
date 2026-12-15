"""Departamentos por pessoa (varios) em entity_department_memberships, com chave composta por entidade.

Copia os blocos quantity__membresia__departamento_cargo de entity_members.profile_custom_fields
para linhas. Nao apaga a chave JSON (rollback); a aplicacao deixa de a ler/gravar.

Revision ID: dept_memberships_entity01
Revises: menusconfig01, auth_attempt_buckets01, memberuser03
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import context, op

revision = "dept_memberships_entity01"
down_revision = ("menusconfig01", "auth_attempt_buckets01", "memberuser03")
branch_labels = None
depends_on = None

LEGACY_KEY = "quantity__membresia__departamento_cargo"


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def _has_unique(table_name: str, constraint_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return constraint_name in {
        c["name"] for c in sa.inspect(op.get_bind()).get_unique_constraints(table_name)
    }


def upgrade() -> None:
    if not _has_unique("departments", "uq_departments_entity_id"):
        op.create_unique_constraint("uq_departments_entity_id", "departments", ["entity_id", "id"])
    if _has_table("entity_department_memberships"):
        return
    op.create_table(
        "entity_department_memberships",
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), primary_key=True),
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("entity_member_id", sa.BigInteger(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("role_name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entity_id", "entity_member_id"],
            ["entity_members.entity_id", "entity_members.id"],
            name="fk_edm_member",
        ),
        sa.ForeignKeyConstraint(
            ["entity_id", "department_id"],
            ["departments.entity_id", "departments.id"],
            name="fk_edm_department",
        ),
        sa.UniqueConstraint(
            "entity_id", "entity_member_id", "department_id", "role_name", name="uq_edm_member_dept_role"
        ),
    )
    op.create_index("ix_edm_entity_member", "entity_department_memberships", ["entity_id", "entity_member_id", "is_active"])
    op.create_index("ix_edm_entity_department", "entity_department_memberships", ["entity_id", "department_id", "is_active"])
    _copy_legacy_blocks()


def _copy_legacy_blocks() -> None:
    bind = op.get_bind()
    departments = {
        (int(entity_id), str(name).strip().lower()): int(dept_id)
        for entity_id, dept_id, name in bind.execute(sa.text("SELECT entity_id, id, name FROM departments"))
    }
    next_ids: dict[int, int] = {}
    people = bind.execute(
        sa.text(
            "SELECT entity_id, id, profile_custom_fields->>:key FROM entity_members "
            "WHERE profile_custom_fields ? :key"
        ),
        {"key": LEGACY_KEY},
    ).all()
    for entity_id, member_id, raw in people:
        try:
            items = json.loads(raw or "[]")
        except (TypeError, ValueError):
            continue
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("custom_departamento") or "").strip().lower()
            role = str(item.get("custom_funcao") or "").strip()
            dept_id = departments.get((int(entity_id), name))
            if dept_id is None or not role:
                print(f"[dept_memberships_entity01] sem departamento/cargo: entidade {entity_id}, pessoa {member_id}, {item}")
                continue
            if int(entity_id) not in next_ids:
                next_ids[int(entity_id)] = int(
                    bind.execute(
                        sa.text("SELECT COALESCE(MAX(id), 0) FROM entity_department_memberships WHERE entity_id = :e"),
                        {"e": int(entity_id)},
                    ).scalar()
                )
            next_ids[int(entity_id)] += 1
            bind.execute(
                sa.text(
                    "INSERT INTO entity_department_memberships "
                    "(entity_id, id, entity_member_id, department_id, role_name, is_active) "
                    "VALUES (:e, :i, :m, :d, :r, true) ON CONFLICT DO NOTHING"
                ),
                {"e": int(entity_id), "i": next_ids[int(entity_id)], "m": int(member_id), "d": dept_id, "r": role},
            )


def downgrade() -> None:
    op.drop_index("ix_edm_entity_department", table_name="entity_department_memberships")
    op.drop_index("ix_edm_entity_member", table_name="entity_department_memberships")
    op.drop_table("entity_department_memberships")
