"""Suporte: ligacoes concedidas pela entidade legado ao suporte Genesis (Owner).

A entidade legado libera acesso por um prazo (1 a SUPPORT_LINK_MAX_DAYS dias). Ao vencer
ou ser encerrada, o acesso do Owner acaba. Todas as acoes ficam registradas em
support_entity_link_events.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base

SUPPORT_LINK_MAX_DAYS = 15
SUPPORT_LINK_DEFAULT_DAYS = 15
SUPPORT_LINK_CLOSE_MANUAL = "manual"
SUPPORT_LINK_CLOSE_EXPIRED = "expirada"


class SupportEntityLink(Base):
    __tablename__ = "support_entity_links"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    granted_by_user_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    granted_by_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    days: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    close_reason: Mapped[str] = mapped_column(String(20), nullable=False, default="", server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_support_entity_links_entity", "entity_id"),
    )


class SupportEntityLinkEvent(Base):
    """Auditoria: criar, encerrar, expirar e abrir entidade pelo Owner."""

    __tablename__ = "support_entity_link_events"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("support_entity_links.id", ondelete="CASCADE"), nullable=False)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    actor_user_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    actor_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_support_entity_link_events_link", "link_id"),
    )
