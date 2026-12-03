"""Fase 0 multi-tenant: tabelas por entidade (aditiva, sem mudar comportamento).

Cria as tabelas do modelo docs/specs/modelo-dados-multi-tenant.md:
- entity_sequences: numeracao sequencial por entidade (id repete-se entre entidades).
- entity_members: pessoa dentro da entidade (substitui members global, fase posterior).
- entity_users: login por entidade (password_hash NULL; sem migracao de senhas).
- roles, entity_user_roles, role_permissions: funcoes por entidade.
- process_record_audit: historico de alteracoes (append-only, controlado pela app).

Todas as chaves de negocio sao (entity_id, id) e as FKs filhas sao compostas,
para impedir ligacoes entre entidades. Nao altera tabelas existentes.

Revision ID: mtfase0_01
Revises: owneradmin01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision = "mtfase0_01"
down_revision = "owneradmin01"
branch_labels = None
depends_on = None


def _ts_cols() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _missing_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return True
    return not sa.inspect(op.get_bind()).has_table(table_name)


def _has_index(table_name: str, index_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return index_name in {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table_name)}


def _has_unique(table_name: str, constraint_name: str) -> bool:
    if context.is_offline_mode():
        return False
    inspector = sa.inspect(op.get_bind())
    return constraint_name in {c["name"] for c in inspector.get_unique_constraints(table_name)}


def upgrade() -> None:
    if _missing_table("entity_sequences"):
        op.create_table(
            "entity_sequences",
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
        sa.Column("table_name", sa.String(80), nullable=False),
        sa.Column("last_value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("entity_id", "table_name", name="pk_entity_sequences"),
    )

    if _missing_table("entity_members"):
        op.create_table(
            "entity_members",
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("primary_phone", sa.String(40), nullable=True),
        sa.Column("profile_custom_fields", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_ts_cols(),
        sa.PrimaryKeyConstraint("entity_id", "id", name="pk_entity_members"),
    )

    if _missing_table("entity_users"):
        op.create_table(
            "entity_users",
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("member_id", sa.BigInteger(), nullable=False),
        sa.Column("login_email", sa.String(255), nullable=False),
        # Sem migracao de senhas: NULL ate o utilizador definir senha nesta entidade.
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("account_status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        *_ts_cols(),
        sa.PrimaryKeyConstraint("entity_id", "id", name="pk_entity_users"),
        sa.ForeignKeyConstraint(
            ["entity_id", "member_id"],
            ["entity_members.entity_id", "entity_members.id"],
            name="fk_entity_users_member",
        ),
        sa.UniqueConstraint("entity_id", "login_email", name="uq_entity_users_login"),
        sa.UniqueConstraint("entity_id", "member_id", name="uq_entity_users_member"),
        sa.CheckConstraint("login_email = lower(login_email)", name="ck_entity_users_email_lower"),
    )
    if not _has_index("entity_users", "ix_entity_users_login_email"):
        op.create_index("ix_entity_users_login_email", "entity_users", ["login_email"])

    # A tabela "roles" ja existe (funcoes de departamento, id global). Nao recriar:
    # apenas garantir unicidade (entity_id, id) para servir de alvo de FK composta.
    if not _has_unique("roles", "uq_roles_entity_id"):
        op.create_unique_constraint("uq_roles_entity_id", "roles", ["entity_id", "id"])

    if _missing_table("entity_user_roles"):
        op.create_table(
            "entity_user_roles",
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("entity_user_id", sa.BigInteger(), nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        *_ts_cols(),
        sa.PrimaryKeyConstraint("entity_id", "entity_user_id", "role_id", name="pk_entity_user_roles"),
        sa.ForeignKeyConstraint(
            ["entity_id", "entity_user_id"], ["entity_users.entity_id", "entity_users.id"],
            name="fk_eur_user",
        ),
        sa.ForeignKeyConstraint(["entity_id", "role_id"], ["roles.entity_id", "roles.id"], name="fk_eur_role"),
    )

    if _missing_table("role_permissions"):
        op.create_table(
            "role_permissions",
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("resource_type", sa.String(20), nullable=False),
        sa.Column("resource_key", sa.String(120), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False, server_default="own"),
        *_ts_cols(),
        sa.PrimaryKeyConstraint("entity_id", "id", name="pk_role_permissions"),
        sa.ForeignKeyConstraint(["entity_id", "role_id"], ["roles.entity_id", "roles.id"], name="fk_rp_role"),
        sa.CheckConstraint(
            "resource_type IN ('menu','section','process','record')", name="ck_rp_resource_type"
        ),
        sa.CheckConstraint(
            "action IN ('view','create','update','delete','export')", name="ck_rp_action"
        ),
        sa.CheckConstraint("scope IN ('own','department','entity')", name="ck_rp_scope"),
    )

    if _missing_table("process_record_audit"):
        op.create_table(
            "process_record_audit",
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("record_id", sa.String(32), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("actor_entity_user_id", sa.BigInteger(), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("before", postgresql.JSONB(), nullable=True),
        sa.Column("after", postgresql.JSONB(), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("entity_id", "id", name="pk_process_record_audit"),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"], name="fk_pra_entity"),
        sa.ForeignKeyConstraint(
            ["entity_id", "actor_entity_user_id"],
            ["entity_users.entity_id", "entity_users.id"],
            name="fk_pra_actor",
        ),
        sa.CheckConstraint("action IN ('create','update','delete','restore')", name="ck_pra_action"),
    )
    if not _has_index("process_record_audit", "ix_pra_entity_record_changed"):
        op.create_index(
        "ix_pra_entity_record_changed", "process_record_audit", ["entity_id", "record_id", "changed_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_pra_entity_record_changed", table_name="process_record_audit")
    op.drop_table("process_record_audit")
    op.drop_table("role_permissions")
    op.drop_table("entity_user_roles")
    op.drop_constraint("uq_roles_entity_id", "roles", type_="unique")
    op.drop_index("ix_entity_users_login_email", table_name="entity_users")
    op.drop_table("entity_users")
    op.drop_table("entity_members")
    op.drop_table("entity_sequences")
