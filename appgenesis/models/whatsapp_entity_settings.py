from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base


class WhatsAppEntitySettings(Base):
    __tablename__ = "whatsapp_entity_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=False,
    )
    graph_api_version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="", server_default=text("''")
    )
    phone_number_id: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", server_default=text("''")
    )
    access_token_ciphertext: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=text("''")
    )
    test_recipient_phone: Mapped[str] = mapped_column(
        String(30), nullable=False, default="", server_default=text("''")
    )
    template_name: Mapped[str] = mapped_column(
        String(120), nullable=False, default="", server_default=text("''")
    )
    template_language: Mapped[str] = mapped_column(
        String(20), nullable=False, default="", server_default=text("''")
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    __table_args__ = (
        UniqueConstraint("entity_id", name="uq_whatsapp_entity_settings_entity"),
    )
