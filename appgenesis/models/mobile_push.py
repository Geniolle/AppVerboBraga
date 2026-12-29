from __future__ import annotations

from typing import Optional

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base


class MobilePushDevice(Base):
    """Token de notificação push de um aparelho com o app ligado.

    Um token por sessão do app. `enabled` é o interruptor do Menu: desligado, o servidor não envia para este aparelho.
    Datas em segundos UTC. docs/specs/notificacoes-push-v1.md
    """

    __tablename__ = "mobile_push_devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("mobile_sessions.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expo_token: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[int] = mapped_column(BigInteger, nullable=False)


class MobilePushSend(Base):
    """Uma notificação por pendência e por pessoa. Apagada quando a pendência é resolvida, para poder voltar a enviar."""

    __tablename__ = "mobile_push_sends"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(160), nullable=False)
    sent_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[Optional[str]] = mapped_column(String(64))

    __table_args__ = (UniqueConstraint("user_id", "dedup_key", name="uq_mobile_push_sends_user_dedup"),)
