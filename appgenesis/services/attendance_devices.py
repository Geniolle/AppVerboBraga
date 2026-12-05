"""Dispositivos (agentes) de presencas: token, autenticacao e registo de presencas detetadas."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.models.attendance import AttendanceDevice, AttendanceRecord
from appgenesis.models.member import MemberEntity
from appgenesis.services.attendance_consent import get_active_consent
from appgenesis.services.attendance_schedule import find_occurrence_for_detection


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_device(session: Session, *, entity_id: int, name: str) -> tuple[AttendanceDevice, str]:
    token = secrets.token_urlsafe(32)
    device = AttendanceDevice(entity_id=entity_id, name=name.strip(), token_hash=_hash(token))
    session.add(device)
    session.commit()
    return device, token


def authenticate_device(session: Session, token: str) -> AttendanceDevice | None:
    device = session.scalar(
        select(AttendanceDevice).where(
            AttendanceDevice.token_hash == _hash(token), AttendanceDevice.active.is_(True)
        )
    )
    if device is not None:
        device.last_seen_at = datetime.now(timezone.utc)
        session.commit()
    return device


def revoke_device(session: Session, *, entity_id: int, device_id: int) -> None:
    device = session.scalar(
        select(AttendanceDevice).where(AttendanceDevice.id == device_id, AttendanceDevice.entity_id == entity_id)
    )
    if device is None:
        raise LookupError("Dispositivo não encontrado.")
    device.active = False
    session.commit()


def _parse_item(item: object) -> tuple[int, datetime, float | None] | None:
    if not isinstance(item, dict):
        return None
    member_id, raw_at, score = item.get("member_id"), item.get("detected_at"), item.get("score")
    if isinstance(member_id, bool) or not isinstance(member_id, int) or not isinstance(raw_at, str):
        return None
    if score is not None and (isinstance(score, bool) or not isinstance(score, (int, float))):
        return None
    try:
        at = datetime.fromisoformat(raw_at)
    except ValueError:
        return None
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    return member_id, at, None if score is None else float(score)


def record_presences(session: Session, *, entity_id: int, items: list[dict]) -> dict:
    accepted = 0
    for item in items:
        parsed = _parse_item(item)
        if parsed is None:
            continue
        member_id, at, score = parsed
        occ = find_occurrence_for_detection(session, entity_id=entity_id, detected_at=at)
        if occ is None:
            continue
        linked = session.scalar(
            select(MemberEntity.id).where(
                MemberEntity.entity_id == entity_id,
                MemberEntity.member_id == member_id,
                MemberEntity.status == "active",
            )
        )
        if linked is None or get_active_consent(session, entity_id=entity_id, member_id=member_id) is None:
            continue
        exists = session.scalar(
            select(AttendanceRecord.id).where(
                AttendanceRecord.occurrence_id == occ.id, AttendanceRecord.member_id == member_id
            )
        )
        if exists is not None:
            continue
        try:
            with session.begin_nested():  # corrida com lote concorrente: o unique decide
                session.add(
                    AttendanceRecord(
                        entity_id=entity_id, occurrence_id=occ.id, member_id=member_id,
                        detected_at=at, source="facial", score=score,
                    )
                )
        except IntegrityError:
            continue
        accepted += 1
    session.commit()
    return {"accepted": accepted, "ignored": len(items) - accepted}
