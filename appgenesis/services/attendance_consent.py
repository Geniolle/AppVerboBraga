"""Consentimento biometrico e embeddings de membros (sempre filtrado por entity_id)."""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings
from appgenesis.models.attendance import (
    AttendanceDevice,
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
    FaceConsent,
    FaceEmbedding,
    OpenFace,
)
from appgenesis.models.member import MemberEntity
from appgenesis.services.attendance_crypto import encode_vector
from appgenesis.services.attendance_face_engine import MODEL_VERSION, FaceEngine


class ConsentTermMissingError(Exception):
    """Entidade sem termo de consentimento configurado."""


class MemberNotInEntityError(Exception):
    """Membro sem vinculo ativo a entidade."""


class ConsentRequiredError(Exception):
    """Membro sem consentimento biometrico ativo."""


@lru_cache(maxsize=1)
def get_face_engine() -> FaceEngine:
    return FaceEngine(settings.ATTENDANCE_MODELS_DIR)


def get_active_consent(session: Session, *, entity_id: int, member_id: int) -> FaceConsent | None:
    return session.scalars(
        select(FaceConsent)
        .where(
            FaceConsent.entity_id == entity_id,
            FaceConsent.member_id == member_id,
            FaceConsent.revoked_at.is_(None),
        )
        .order_by(FaceConsent.id.desc())
    ).first()


def _require_active_member(session: Session, entity_id: int, member_id: int) -> None:
    link = session.scalars(
        select(MemberEntity.id).where(
            MemberEntity.entity_id == entity_id,
            MemberEntity.member_id == member_id,
            MemberEntity.status == "active",
        )
    ).first()
    if link is None:
        raise MemberNotInEntityError("Membro sem vinculo ativo a entidade.")


def grant_consent(
    session: Session, *, entity_id: int, member_id: int, source: str, granted_by_user_id: int
) -> FaceConsent:
    cfg = session.get(AttendanceSettings, entity_id)
    if cfg is None or not (cfg.consent_term_text or "").strip() or cfg.consent_term_version < 1:
        raise ConsentTermMissingError("Termo de consentimento por configurar.")
    _require_active_member(session, entity_id, member_id)
    existing = get_active_consent(session, entity_id=entity_id, member_id=member_id)
    if existing is not None:
        return existing
    consent = FaceConsent(
        entity_id=entity_id,
        member_id=member_id,
        term_version=cfg.consent_term_version,
        source=source,
        granted_by_user_id=granted_by_user_id,
    )
    session.add(consent)
    session.flush()
    return consent


def revoke_consent(session: Session, *, entity_id: int, member_id: int) -> None:
    now = datetime.now(timezone.utc)
    for consent in session.scalars(
        select(FaceConsent).where(
            FaceConsent.entity_id == entity_id,
            FaceConsent.member_id == member_id,
            FaceConsent.revoked_at.is_(None),
        )
    ):
        consent.revoked_at = now
    session.execute(
        delete(FaceEmbedding).where(FaceEmbedding.entity_id == entity_id, FaceEmbedding.member_id == member_id)
    )
    session.flush()


def add_member_embedding(
    session: Session,
    *,
    entity_id: int,
    member_id: int,
    image_bytes: bytes,
    source: str,
    embed: Callable[[bytes], list[float]],
) -> FaceEmbedding:
    _require_active_member(session, entity_id, member_id)
    if get_active_consent(session, entity_id=entity_id, member_id=member_id) is None:
        raise ConsentRequiredError("Consentimento biometrico em falta.")
    row = FaceEmbedding(
        entity_id=entity_id,
        member_id=member_id,
        vector_encrypted=encode_vector(embed(image_bytes)),
        model_version=MODEL_VERSION,
        source=source,
    )
    session.add(row)
    session.flush()
    return row


_MEMBER_DATA = (
    (FaceEmbedding, FaceEmbedding.member_id),
    (FaceConsent, FaceConsent.member_id),
    (AttendanceRecord, AttendanceRecord.member_id),
    (OpenFace, OpenFace.resolved_member_id),
)


def erase_member_attendance_data(session: Session, *, entity_id: int, member_id: int) -> None:
    """Pedido RGPD: apaga tudo o que a biometria de presencas guarda sobre o membro nesta entidade."""
    for model, col in _MEMBER_DATA:
        session.execute(delete(model).where(model.entity_id == entity_id, col == member_id))
    session.flush()


def delete_member_attendance_data(session: Session, *, member_id: int) -> None:
    """Membro apagado: remove os dados de presenca dele em todas as entidades (as FKs nao tem cascade)."""
    for model, col in _MEMBER_DATA:
        session.execute(delete(model).where(col == member_id))
    session.flush()


def delete_entity_attendance_data(session: Session, *, entity_id: int) -> None:
    """Entidade apagada: remove todas as tabelas de presencas dela, filhos primeiro (FKs sem cascade)."""
    for model in (
        AttendanceRecord, OpenFace, AttendanceOccurrence, AttendanceService, FaceEmbedding, FaceConsent,
        AttendanceDevice, AttendanceSettings,
    ):
        session.execute(delete(model).where(model.entity_id == entity_id))
    session.flush()


def update_consent_term(session: Session, *, entity_id: int, text: str) -> int:
    cfg = session.get(AttendanceSettings, entity_id)
    if cfg is None:
        cfg = AttendanceSettings(entity_id=entity_id, consent_term_version=0)
        session.add(cfg)
    cfg.consent_term_text = text
    cfg.consent_term_version = (cfg.consent_term_version or 0) + 1
    session.flush()
    return cfg.consent_term_version
