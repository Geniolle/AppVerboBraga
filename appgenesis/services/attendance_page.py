"""Contexto das abas do menu Presencas (so admin da entidade; tudo filtrado por entity_id)."""

from __future__ import annotations

import json
from typing import Any, MutableMapping

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models.attendance import AttendanceDevice, AttendanceService, AttendanceSettings, FaceConsent, FaceEmbedding
from appgenesis.models.member import Member, MemberEntity
from appgenesis.services.attendance_schedule import LISBON

# ###################################################################################
# (1) CONSTANTES E TOKEN DE DISPOSITIVO (MOSTRADO UMA VEZ)
# ###################################################################################

WEEKDAYS = (
    (0, "Segunda-feira"),
    (1, "Terça-feira"),
    (2, "Quarta-feira"),
    (3, "Quinta-feira"),
    (4, "Sexta-feira"),
    (5, "Sábado"),
    (6, "Domingo"),
)
DEVICE_TOKEN_SESSION_KEY = "attendance_device_token"


def take_device_token(request_session: MutableMapping[str, Any]) -> str:
    """Le e apaga o token recem-criado: so aparece na primeira pagina apos criar o dispositivo."""
    return str(request_session.pop(DEVICE_TOKEN_SESSION_KEY, "") or "")


def parse_alert_member_ids(raw: str | None) -> list[int]:
    try:
        values = json.loads(raw or "[]")
    except ValueError:
        return []
    return [int(v) for v in values if isinstance(v, int) and not isinstance(v, bool)] if isinstance(values, list) else []


def _hhmm(value) -> str:
    return value.strftime("%H:%M") if value is not None else ""


# ###################################################################################
# (2) CONTEXTO DAS ABAS
# ###################################################################################


def build_attendance_context(
    session: Session, *, entity_id: int | None, is_admin: bool, edit_service_id: str = ""
) -> dict:
    if not is_admin or entity_id is None:
        return {"attendance_is_admin": False}

    cfg = session.get(AttendanceSettings, entity_id)
    weekday_labels = dict(WEEKDAYS)
    services = [
        {
            "id": row.id,
            "name": row.name,
            "weekday": row.weekday,
            "service_date": row.service_date.isoformat() if row.service_date else "",
            "when_label": weekday_labels.get(row.weekday, "") if row.weekday is not None else row.service_date.strftime("%d/%m/%Y"),
            "start_time": _hhmm(row.start_time),
            "end_time": _hhmm(row.end_time),
            "capture_start": _hhmm(row.capture_start),
            "capture_end": _hhmm(row.capture_end),
            "active": bool(row.active),
        }
        for row in session.scalars(
            select(AttendanceService)
            .where(AttendanceService.entity_id == entity_id)
            .order_by(AttendanceService.active.desc(), AttendanceService.name)
        )
    ]
    devices = [
        {
            "id": row.id,
            "name": row.name,
            "active": bool(row.active),
            "last_seen": row.last_seen_at.astimezone(LISBON).strftime("%d/%m/%Y %H:%M") if row.last_seen_at else "",
        }
        for row in session.scalars(
            select(AttendanceDevice)
            .where(AttendanceDevice.entity_id == entity_id)
            .order_by(AttendanceDevice.active.desc(), AttendanceDevice.name)
        )
    ]
    consented = set(
        session.scalars(
            select(FaceConsent.member_id).where(FaceConsent.entity_id == entity_id, FaceConsent.revoked_at.is_(None))
        )
    )
    embeddings = dict(
        session.execute(
            select(FaceEmbedding.member_id, func.count(FaceEmbedding.id))
            .where(FaceEmbedding.entity_id == entity_id)
            .group_by(FaceEmbedding.member_id)
        ).all()
    )
    members = [
        {
            "id": member_id,
            "name": name,
            "email": email,
            "has_consent": member_id in consented,
            "embeddings": int(embeddings.get(member_id, 0)),
            "track_attendance": bool(track),
        }
        for member_id, name, email, track in session.execute(
            select(Member.id, Member.full_name, Member.email, MemberEntity.track_attendance)
            .join(MemberEntity, MemberEntity.member_id == Member.id)
            .where(MemberEntity.entity_id == entity_id, MemberEntity.status == "active")
            .order_by(Member.full_name, Member.email)
        )
    ]
    edit_service = next((s for s in services if str(s["id"]) == str(edit_service_id or "").strip()), None)
    return {
        "attendance_is_admin": True,
        "attendance_settings": {
            "enabled": bool(cfg.enabled) if cfg else False,
            "absence_streak_threshold": cfg.absence_streak_threshold if cfg else 2,
            "alert_member_ids": parse_alert_member_ids(cfg.alert_member_ids if cfg else "[]"),
            "consent_term_text": cfg.consent_term_text if cfg else "",
            "consent_term_version": cfg.consent_term_version if cfg else 0,
        },
        "attendance_services": services,
        "attendance_edit_service": edit_service,
        "attendance_devices": devices,
        "attendance_members": members,
        "attendance_weekdays": WEEKDAYS,
    }
