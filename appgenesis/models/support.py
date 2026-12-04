"""Suporte: solicitacoes das entidades e conversa com o Owner (multi-tenant por entity_id).

Cada solicitacao pertence a uma entidade. Mensagens referenciam a solicitacao com FK composta
(entity_id, ticket_id), impedindo ligacao entre entidades.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base

SUPPORT_STATUS_OPEN = "aberto"
SUPPORT_STATUS_IN_PROGRESS = "em_atendimento"
SUPPORT_STATUS_RESOLVED = "resolvido"
SUPPORT_STATUS_CLOSED = "fechado"
SUPPORT_STATUS_INFO_GENESIS = "informacao_genesis"
SUPPORT_STATUSES = (
    SUPPORT_STATUS_OPEN,
    SUPPORT_STATUS_IN_PROGRESS,
    SUPPORT_STATUS_INFO_GENESIS,
    SUPPORT_STATUS_RESOLVED,
    SUPPORT_STATUS_CLOSED,
)
SUPPORT_STATUS_LABELS = {
    SUPPORT_STATUS_OPEN: "Aberto",
    SUPPORT_STATUS_IN_PROGRESS: "Em atendimento",
    SUPPORT_STATUS_INFO_GENESIS: "Informação para Genesis",
    SUPPORT_STATUS_RESOLVED: "Resolvido",
    SUPPORT_STATUS_CLOSED: "Fechado",
}
SUPPORT_CONFIRM_DAYS = 15


class SupportTicketCounter(Base):
    """Ultimo sequencial de codigo de solicitacao, global para todas as entidades."""

    __tablename__ = "support_ticket_counters"

    key: Mapped[str] = mapped_column(String(20), primary_key=True)
    last_value: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), nullable=False, default=0, server_default=text("0"))


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(10), nullable=False, default="", server_default=text("''"))
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    related_menu_key: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default=text("''"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=SUPPORT_STATUS_OPEN, server_default=text("'aberto'"))
    created_by_user_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    created_by_email: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    owner_unread: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    entity_unread: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_support_tickets_entity_id"),
        UniqueConstraint("code", name="uq_support_tickets_code"),
        Index("ix_support_tickets_entity", "entity_id"),
    )


class SupportMessage(Base):
    __tablename__ = "support_messages"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    ticket_id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), nullable=False)
    author_user_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    author_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    author_is_owner: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "ticket_id"],
            ["support_tickets.entity_id", "support_tickets.id"],
            name="fk_support_messages_ticket",
            ondelete="CASCADE",
        ),
        Index("ix_support_messages_ticket", "entity_id", "ticket_id"),
    )


class SupportEvent(Base):
    """Log de atividades do pedido: abertura e mudancas de estado."""

    __tablename__ = "support_events"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    ticket_id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), nullable=False)
    actor_user_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    actor_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["entity_id", "ticket_id"],
            ["support_tickets.entity_id", "support_tickets.id"],
            name="fk_support_events_ticket",
            ondelete="CASCADE",
        ),
        Index("ix_support_events_ticket", "entity_id", "ticket_id"),
    )
