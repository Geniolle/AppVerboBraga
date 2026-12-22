"""Rostos em aberto (nao reconhecidos): guarda, lista, associa a membro, ignora e expira."""

from __future__ import annotations

import base64
import logging
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.models.attendance import AttendanceOccurrence, AttendanceRecord, FaceEmbedding, OpenFace
from appgenesis.services.attendance_consent import (
    ConsentRequiredError,
    _require_active_member,
    get_active_consent,
)
from appgenesis.services.attendance_crypto import (
    AttendanceDataError,
    decode_vector,
    decrypt_bytes,
    encrypt_bytes,
    encode_vector,
)
from appgenesis.services.attendance_face_engine import MODEL_VERSION, cosine
from appgenesis.services.attendance_schedule import LISBON

OPEN_FACE_TTL_DAYS = 7
# Dedup de rostos em aberto é mais permissivo que o reconhecimento de membros (0.363): capturas de
# uma mesma pessoa, com pose e luz diferentes, ficam abaixo de 0.363 e não se juntavam.
OPEN_FACE_MERGE_THRESHOLD = 0.25
log = logging.getLogger(__name__)


class OpenFaceExpiredError(Exception):
    """A ocorrencia ja passou o prazo de revisao de rostos em aberto."""


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _expires_at(occurrence_date: date) -> datetime:
    end = datetime.combine(occurrence_date + timedelta(days=OPEN_FACE_TTL_DAYS), time.max, tzinfo=LISBON)
    return end.astimezone(timezone.utc)


def _get_open(session: Session, entity_id: int, open_face_id: int) -> OpenFace:
    face = session.scalar(select(OpenFace).where(OpenFace.id == open_face_id, OpenFace.entity_id == entity_id))
    if face is None or face.status != "aberto":
        raise LookupError("Rosto em aberto não encontrado.")
    return face


def store_open_face(
    session: Session,
    *,
    entity_id: int,
    occurrence_id: int,
    crop: bytes,
    vector: list[float],
    capture_count: int,
    first_seen_at: datetime,
    last_seen_at: datetime,
) -> OpenFace:
    occ = session.scalar(
        select(AttendanceOccurrence).where(
            AttendanceOccurrence.id == occurrence_id, AttendanceOccurrence.entity_id == entity_id
        )
    )
    if occ is None:
        raise LookupError("Ocorrência não encontrada.")
    expires_at = _expires_at(occ.occurrence_date)
    if datetime.now(timezone.utc) >= expires_at:
        raise OpenFaceExpiredError("Ocorrência expirada.")
    # Mesma pessoa que voltou depois de sair da camara: soma a um rosto em aberto, nao cria outro.
    for same in session.scalars(
        select(OpenFace).where(
            OpenFace.entity_id == entity_id, OpenFace.occurrence_id == occ.id, OpenFace.status == "aberto"
        )
    ):
        if cosine(vector, decode_vector(same.vector_encrypted)) >= OPEN_FACE_MERGE_THRESHOLD:
            same.capture_count += capture_count
            same.first_seen_at = min(_utc(same.first_seen_at), _utc(first_seen_at))
            same.last_seen_at = max(_utc(same.last_seen_at), _utc(last_seen_at))
            session.commit()
            return same
    face = OpenFace(
        entity_id=entity_id,
        occurrence_id=occ.id,
        crop_encrypted=encrypt_bytes(crop),
        vector_encrypted=encode_vector(vector),
        capture_count=capture_count,
        first_seen_at=_utc(first_seen_at),
        last_seen_at=_utc(last_seen_at),
        expires_at=expires_at,
    )
    session.add(face)
    session.commit()
    return face


def list_open_faces(session: Session, *, entity_id: int, occurrence_id: int) -> list[dict]:
    rows = session.scalars(
        select(OpenFace)
        .where(
            OpenFace.entity_id == entity_id,
            OpenFace.occurrence_id == occurrence_id,
            OpenFace.status == "aberto",
        )
        .order_by(OpenFace.id)
    ).all()
    items = []
    for r in rows:
        try:
            crop = decrypt_bytes(r.crop_encrypted or b"")
        except AttendanceDataError:
            log.warning("Recorte do rosto %s ilegivel; ignorado.", r.id)
            continue
        items.append(
            {
                "id": r.id,
                "capture_count": r.capture_count,
                "first_seen_at": r.first_seen_at,
                "last_seen_at": r.last_seen_at,
                "crop_b64": base64.b64encode(crop).decode("ascii"),
            }
        )
    return items


def associate_open_face(
    session: Session, *, entity_id: int, open_face_id: int, member_id: int, actor_user_id: int
) -> AttendanceRecord:
    face = _get_open(session, entity_id, open_face_id)
    _require_active_member(session, entity_id, member_id)
    if get_active_consent(session, entity_id=entity_id, member_id=member_id) is None:
        raise ConsentRequiredError("Consentimento biometrico em falta.")
    if face.vector_encrypted is None:
        raise LookupError("Rosto em aberto sem vetor.")
    session.add(
        FaceEmbedding(
            entity_id=entity_id,
            member_id=member_id,
            vector_encrypted=face.vector_encrypted,
            model_version=MODEL_VERSION,
            source="associacao",
        )
    )

    def _existing() -> AttendanceRecord | None:
        return session.scalar(
            select(AttendanceRecord).where(
                AttendanceRecord.occurrence_id == face.occurrence_id, AttendanceRecord.member_id == member_id
            )
        )

    record = _existing()
    if record is None:
        try:
            with session.begin_nested():  # corrida: o unique decide
                record = AttendanceRecord(
                    entity_id=entity_id, occurrence_id=face.occurrence_id, member_id=member_id,
                    detected_at=_utc(face.last_seen_at), source="associacao",
                )
                session.add(record)
        except IntegrityError:
            record = _existing()
    face.status = "associado"
    face.resolved_member_id = member_id
    face.resolved_by_user_id = actor_user_id
    face.crop_encrypted = None
    face.vector_encrypted = None
    session.commit()
    return record


def ignore_open_face(session: Session, *, entity_id: int, open_face_id: int, actor_user_id: int) -> None:
    face = _get_open(session, entity_id, open_face_id)
    face.status = "ignorado"
    face.resolved_by_user_id = actor_user_id
    face.crop_encrypted = None
    face.vector_encrypted = None
    session.commit()


def purge_expired_open_faces(session: Session, *, now: datetime) -> int:
    # Todos os estados: associado/ignorado guardam membro e hora sem mais utilidade (a presenca fica no registo).
    result = session.execute(
        delete(OpenFace).where(OpenFace.expires_at <= _utc(now)),
        execution_options={"synchronize_session": False},  # evaluator Python compara naive/aware (SQLite)
    )
    session.commit()
    return result.rowcount
