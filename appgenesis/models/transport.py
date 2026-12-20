from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base


class TransportRequest(Base):
    """Request de transporte de configuracao (estilo SAP): STGK000001 no staging, PRDK000001 em producao."""

    __tablename__ = "transport_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), nullable=False, unique=True)
    environment: Mapped[str] = mapped_column(String(20), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    # aberta: recebe objetos; liberada: imutavel, pronta para transportar.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="aberta", server_default=text("'aberta'"))
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    entity_number: Mapped[Optional[int]] = mapped_column(Integer)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False, default="", server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    released_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    released_by_name: Mapped[Optional[str]] = mapped_column(String(150))
    destination_environment: Mapped[Optional[str]] = mapped_column(String(20))
    delivery_id: Mapped[Optional[str]] = mapped_column(String(36))
    delivery_status: Mapped[Optional[str]] = mapped_column(String(20))
    delivery_error: Mapped[Optional[str]] = mapped_column(String(500))

    __table_args__ = (UniqueConstraint("delivery_id", name="uq_transport_requests_delivery_id"),)


class TransportRequestObject(Base):
    """Objeto de configuracao gravado numa request. O conteudo (payload) e capturado ao liberar."""

    __tablename__ = "transport_request_objects"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("transport_requests.id", ondelete="CASCADE"), nullable=False)
    object_type: Mapped[str] = mapped_column(String(40), nullable=False)
    object_key: Mapped[str] = mapped_column(String(200), nullable=False)
    # Nº da entidade dona da linha (menus partilhados pertencem ao owner).
    owner_entity_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    label: Mapped[str] = mapped_column(String(200), nullable=False, default="", server_default=text("''"))
    change_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    first_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_changed_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    payload: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint(
            "request_id", "object_type", "object_key", "owner_entity_number",
            name="uq_transport_request_objects_object",
        ),
    )


class TransportCurrentRequest(Base):
    """Request atual de cada utilizador: onde caem as gravacoes de configuracao."""

    __tablename__ = "transport_current_requests"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("transport_requests.id", ondelete="CASCADE"), nullable=False)


class TransportImport(Base):
    """Importacao de uma request liberada noutro ambiente: pendente (diff) -> aplicada -> desfeita."""

    __tablename__ = "transport_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_code: Mapped[str] = mapped_column(String(12), nullable=False)
    source_environment: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False, default="", server_default=text("''"))
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Ficheiro da request (JSON) tal como foi carregado.
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # pendente | aplicada | desfeita | cancelada
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pendente", server_default=text("'pendente'"))
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    imported_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    imported_by_name: Mapped[str] = mapped_column(String(150), nullable=False, default="", server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    undone_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Linhas de configuracao antes de aplicar (para Desfazer importacao).
    snapshot: Mapped[Optional[str]] = mapped_column(Text)
    # Resumo do que foi aplicado / saltado.
    result: Mapped[Optional[str]] = mapped_column(Text)
    delivery_id: Mapped[Optional[str]] = mapped_column(String(36))

    __table_args__ = (UniqueConstraint("delivery_id", name="uq_transport_imports_delivery_id"),)
