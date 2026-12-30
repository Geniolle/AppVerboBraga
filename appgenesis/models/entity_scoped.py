"""Modelos multi-tenant (fase 0): dados sempre por entidade (entity_id, id).

Espelham a migration mtfase0_01. Regras (docs/specs/modelo-dados-multi-tenant.md):
- id e sequencial por entidade; a chave e (entity_id, id).
- Filhas referenciam o pai com FK composta, impedindo ligacoes entre entidades.
- Login e senha sao por entidade (entity_users); nao ha senha migrada.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base, TimestampMixin


class EntitySequence(Base):
    """Ultimo valor usado por tabela dentro de cada entidade."""

    __tablename__ = "entity_sequences"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    table_name: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_value: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))


class EntityMember(TimestampMixin, Base):
    """Pessoa dentro de uma entidade. Dados pessoais nao sao partilhados entre entidades."""

    __tablename__ = "entity_members"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False, server_default=text("''"))
    email: Mapped[Optional[str]] = mapped_column(String(255))
    primary_phone: Mapped[Optional[str]] = mapped_column(String(40))
    profile_custom_fields: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'")
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Ponte transitoria para members.id (fatia D). Uma pessoa legada tem uma linha por entidade.
    legacy_member_id: Mapped[Optional[int]] = mapped_column(BigInteger)

    # Dados pessoais por entidade (espelho de members; fatia D, migracao mtfase0_03).
    gender: Mapped[Optional[str]] = mapped_column(String(20))
    birth_date: Mapped[Optional[date]] = mapped_column(Date)
    country: Mapped[Optional[str]] = mapped_column(String(120))
    secondary_phone: Mapped[Optional[str]] = mapped_column(String(30))
    address: Mapped[Optional[str]] = mapped_column(String(255))
    city: Mapped[Optional[str]] = mapped_column(String(120))
    freguesia: Mapped[Optional[str]] = mapped_column(String(120))
    postal_code: Mapped[Optional[str]] = mapped_column(String(30))
    whatsapp_verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unknown", server_default=text("'unknown'")
    )
    whatsapp_notice_opt_in: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    whatsapp_last_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    whatsapp_last_error: Mapped[Optional[str]] = mapped_column(Text)
    whatsapp_last_wa_id: Mapped[Optional[str]] = mapped_column(String(64))
    whatsapp_last_message_id: Mapped[Optional[str]] = mapped_column(String(128))
    training_discipulado_verbo_vida: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    training_ebvv: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    training_rhema: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    training_escola_ministerial: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    training_escola_missoes: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    training_outros: Mapped[Optional[str]] = mapped_column(String(255))
    marital_status: Mapped[Optional[str]] = mapped_column(String(50))
    baptism_date: Mapped[Optional[date]] = mapped_column(Date)
    photo_url: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    spouse_name: Mapped[Optional[str]] = mapped_column(String(200))
    children: Mapped[Optional[str]] = mapped_column(Text)
    household: Mapped[Optional[str]] = mapped_column(Text)
    profession: Mapped[Optional[str]] = mapped_column(String(120))
    identification_document: Mapped[Optional[str]] = mapped_column(String(100))
    tax_number: Mapped[Optional[str]] = mapped_column(String(50))
    member_status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default=text("'active'"))
    is_collaborator: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    first_collaboration_date: Mapped[Optional[date]] = mapped_column(Date)

    __table_args__ = (
        UniqueConstraint("entity_id", "legacy_member_id", name="uq_entity_members_legacy"),
    )


class EntityUser(TimestampMixin, Base):
    """Login de uma pessoa numa entidade. Email e senha sao por entidade."""

    __tablename__ = "entity_users"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    member_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    login_email: Mapped[str] = mapped_column(String(255), nullable=False)
    # Sem migracao de senhas: NULL ate o utilizador definir senha nesta entidade.
    password_hash: Mapped[Optional[str]] = mapped_column(Text)
    account_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "member_id"],
            ["entity_members.entity_id", "entity_members.id"],
            name="fk_entity_users_member",
        ),
        UniqueConstraint("entity_id", "login_email", name="uq_entity_users_login"),
        UniqueConstraint("entity_id", "member_id", name="uq_entity_users_member"),
        CheckConstraint("login_email = lower(login_email)", name="ck_entity_users_email_lower"),
        Index("ix_entity_users_login_email", "login_email"),
    )


class EntityUserRole(Base):
    """Funcao atribuida a um utilizador da mesma entidade (roles.entity_id, roles.id)."""

    __tablename__ = "entity_user_roles"

    entity_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    role_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "entity_user_id"], ["entity_users.entity_id", "entity_users.id"], name="fk_eur_user"
        ),
        ForeignKeyConstraint(["entity_id", "role_id"], ["roles.entity_id", "roles.id"], name="fk_eur_role"),
    )


class RolePermission(TimestampMixin, Base):
    """Permissao de uma funcao sobre um recurso, com alcance (scope)."""

    __tablename__ = "role_permissions"

    entity_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    role_id: Mapped[int] = mapped_column(Integer, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(20), nullable=False)
    resource_key: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    scope: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'own'"))

    __table_args__ = (
        ForeignKeyConstraint(["entity_id", "role_id"], ["roles.entity_id", "roles.id"], name="fk_rp_role"),
        CheckConstraint(
            "resource_type IN ('menu','section','process','record')", name="ck_rp_resource_type"
        ),
        CheckConstraint("action IN ('view','create','update','delete','export')", name="ck_rp_action"),
        CheckConstraint("scope IN ('own','department','entity')", name="ck_rp_scope"),
    )


class ProcessRecordAudit(Base):
    """Historico de alteracoes de registos (append-only na aplicacao)."""

    __tablename__ = "process_record_audit"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    record_id: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_entity_user_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    before: Mapped[Optional[dict]] = mapped_column(JSONB)
    after: Mapped[Optional[dict]] = mapped_column(JSONB)
    request_id: Mapped[Optional[str]] = mapped_column(String(64))

    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "actor_entity_user_id"],
            ["entity_users.entity_id", "entity_users.id"],
            name="fk_pra_actor",
        ),
        CheckConstraint("action IN ('create','update','delete','restore')", name="ck_pra_action"),
        Index("ix_pra_entity_record_changed", "entity_id", "record_id", "changed_at"),
    )


class EntityMenu(TimestampMixin, Base):
    """Aba (menu) criada por uma entidade. Sem limite de abas; so pertence a entidade."""

    __tablename__ = "entity_menus"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    menu_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class EntityMenuField(TimestampMixin, Base):
    """Campo de uma aba da entidade. Novo campo = nova linha, sem migracao."""

    __tablename__ = "entity_menu_fields"
    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "menu_key"],
            ["entity_menus.entity_id", "entity_menus.menu_key"],
            name="fk_emf_menu",
        ),
        CheckConstraint("field_type IN ('text','number','email','phone','date','flag','select','textarea','header')", name="ck_emf_type"),
    )

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    menu_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    field_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    field_type: Mapped[str] = mapped_column(String(20), nullable=False, default="text", server_default=text("'text'"))
    label: Mapped[str] = mapped_column(String(200), nullable=False, default="", server_default=text("''"))
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class EntityMemberFieldValue(TimestampMixin, Base):
    """Valor de um campo de aba para uma pessoa da entidade (chave/valor)."""

    __tablename__ = "entity_member_field_values"
    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "entity_member_id"],
            ["entity_members.entity_id", "entity_members.id"],
            name="fk_emfv_member",
        ),
        ForeignKeyConstraint(
            ["entity_id", "menu_key", "field_key"],
            ["entity_menu_fields.entity_id", "entity_menu_fields.menu_key", "entity_menu_fields.field_key"],
            name="fk_emfv_field",
        ),
        Index("ix_emfv_entity_field", "entity_id", "menu_key", "field_key"),
    )

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    entity_member_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    menu_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    field_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[Optional[str]] = mapped_column(Text)


class EntityDepartmentMembership(TimestampMixin, Base):
    """Pessoa da entidade num departamento, com o cargo nesse departamento (um ou mais por pessoa)."""

    __tablename__ = "entity_department_memberships"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entity_member_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    department_id: Mapped[int] = mapped_column(Integer, nullable=False)
    role_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    # Editado pela propria pessoa, por linha (departamento + cargo): disponibilidade e ligacao de escala.
    availability: Mapped[str | None] = mapped_column(String(120), nullable=True)
    scale_link_entity_member_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Cargos do departamento que a pessoa exerce (nomes), atribuidos pelo lider em Contactos.
    positions: Mapped[list[str] | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"), nullable=True
    )
    # Configuracao da escala dada pelo lider na Equipa (so o que preencheu; vazio = valores por defeito).
    scale_settings: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"), nullable=True
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "entity_member_id"],
            ["entity_members.entity_id", "entity_members.id"],
            name="fk_edm_member",
        ),
        ForeignKeyConstraint(
            ["entity_id", "scale_link_entity_member_id"],
            ["entity_members.entity_id", "entity_members.id"],
            name="fk_edm_scale_link",
        ),
        ForeignKeyConstraint(
            ["entity_id", "department_id"],
            ["departments.entity_id", "departments.id"],
            name="fk_edm_department",
        ),
        UniqueConstraint(
            "entity_id", "entity_member_id", "department_id", "role_name", name="uq_edm_member_dept_role"
        ),
        Index("ix_edm_entity_member", "entity_id", "entity_member_id", "is_active"),
        Index("ix_edm_entity_department", "entity_id", "department_id", "is_active"),
        Index("ix_edm_entity_scale_link", "entity_id", "scale_link_entity_member_id"),
    )
