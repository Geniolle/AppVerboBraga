from __future__ import annotations

from typing import Optional

from sqlalchemy import BigInteger, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base


class MobileSession(Base):
    """Aparelho com o app ligado a uma conta. Os tokens nunca se guardam: so o hash do de renovacao.

    Datas em segundos UTC (como auth_attempt_buckets). docs/specs/api-app-v1.md
    """

    __tablename__ = "mobile_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), nullable=False)
    entity_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # Copia das versoes no momento do login: mudar a palavra-passe fecha o app, como fecha o site.
    session_version: Mapped[str] = mapped_column(String(32), nullable=False)
    credential_version: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_credential_version: Mapped[str] = mapped_column(String(64), nullable=False)

    refresh_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_refresh_hash: Mapped[Optional[str]] = mapped_column(String(64))
    rotated_at: Mapped[int] = mapped_column(BigInteger, nullable=False)

    device_name: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default=text("''"))
    platform: Mapped[str] = mapped_column(String(20), nullable=False, default="", server_default=text("''"))
    app_version: Mapped[str] = mapped_column(String(20), nullable=False, default="", server_default=text("''"))

    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_seen_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
    revoked_at: Mapped[Optional[int]] = mapped_column(BigInteger)
