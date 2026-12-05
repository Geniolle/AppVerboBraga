"""Contexto das abas do menu Presencas (so admin da entidade; tudo filtrado por entity_id)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Mapping, MutableMapping

from sqlalchemy import func, select, union
from sqlalchemy.orm import Session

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
from appgenesis.models.member import Member, MemberEntity
from appgenesis.models.user import User
from appgenesis.services.attendance_alerts import entity_admin_member_ids
from appgenesis.services.attendance_consent import get_active_consent
from appgenesis.services.attendance_crypto import AttendanceKeyMissingError
from appgenesis.services.attendance_open_faces import list_open_faces
from appgenesis.services.attendance_report import build_occurrence_report
from appgenesis.services.attendance_schedule import LISBON

log = logging.getLogger(__name__)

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
MAX_DB_ID = 2_147_483_647
RECENT_OCCURRENCES = 100
STATUS_LABELS = {"aberto": "Aberto", "em_revisao": "Em revisão", "concluido": "Concluído"}
SOURCE_LABELS = {"facial": "Reconhecimento facial", "associacao": "Associação"}


def parse_id(raw: Any) -> int | None:
    """Id/numero vindo de formulario ou URL: so digitos ASCII ate ao limite do INTEGER; senao None (nunca 500)."""
    text = str(raw or "").strip()
    if not (text.isascii() and text.isdigit()) or int(text) > MAX_DB_ID:
        return None
    return int(text)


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


def _lisbon(value: datetime | str | None, fmt: str) -> str:
    if not value:
        return ""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:  # SQLite devolve naive; a BD guarda UTC
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(LISBON).strftime(fmt)


def _counts_by_occurrence(session: Session, column, *where) -> dict[int, int]:
    return dict(session.execute(select(column, func.count()).where(*where).group_by(column)).all())


def _report_context(
    session: Session, entity_id: int, occurrence_id: str, include_open_faces: bool
) -> dict:
    rows = session.execute(
        select(AttendanceOccurrence, AttendanceService.name)
        .join(AttendanceService, AttendanceService.id == AttendanceOccurrence.service_id)
        .where(AttendanceOccurrence.entity_id == entity_id)
        .order_by(AttendanceOccurrence.capture_start_at.desc(), AttendanceOccurrence.id.desc())
        .limit(RECENT_OCCURRENCES)
    ).all()
    ids = [occ.id for occ, _ in rows]
    present = _counts_by_occurrence(
        session, AttendanceRecord.occurrence_id,
        AttendanceRecord.entity_id == entity_id, AttendanceRecord.occurrence_id.in_(ids),
    )
    open_faces = _counts_by_occurrence(
        session, OpenFace.occurrence_id,
        OpenFace.entity_id == entity_id, OpenFace.occurrence_id.in_(ids), OpenFace.status == "aberto",
    )
    occurrences = [
        {
            "id": occ.id,
            "date": occ.occurrence_date.strftime("%d/%m/%Y"),
            "service_name": name,
            "status": occ.status,
            "status_label": STATUS_LABELS.get(occ.status, occ.status),
            "present_count": present.get(occ.id, 0),
            "open_faces_count": open_faces.get(occ.id, 0),
        }
        for occ, name in rows
    ]
    wanted = parse_id(occurrence_id)
    # shortcut: so se escolhe entre as RECENT_OCCURRENCES mais recentes; alargar se pedirem relatorios antigos.
    selected = next((o for o in occurrences if o["id"] == wanted), None)
    if selected is None:
        selected = next((o for o in occurrences if o["status"] != "aberto"), occurrences[0] if occurrences else None)
    if selected is None:
        return {"attendance_occurrences": [], "attendance_selected_occurrence_id": None,
                "attendance_selected_occurrence": None, "attendance_report": None, "attendance_open_faces": []}

    report = build_occurrence_report(session, entity_id=entity_id, occurrence_id=selected["id"])
    for item in report["present"]:
        item["time"] = _lisbon(item["detected_at"], "%H:%M")
        item["source_label"] = SOURCE_LABELS.get(item["source"], item["source"])
    occ_info = report["occurrence"]
    report["can_complete_review"] = occ_info["status"] == "em_revisao" and not occ_info["review_completed_at"]
    report["review_completed_label"] = _lisbon(occ_info["review_completed_at"], "%d/%m/%Y %H:%M")

    faces: list[dict] = []
    if include_open_faces:
        try:
            faces = list_open_faces(session, entity_id=entity_id, occurrence_id=selected["id"])
        except AttendanceKeyMissingError:
            log.warning("ATTENDANCE_DATA_KEY em falta: rostos em aberto nao mostrados.")
        for face in faces:
            face["first_seen"] = _lisbon(face["first_seen_at"], "%H:%M")
            face["last_seen"] = _lisbon(face["last_seen_at"], "%H:%M")
    return {
        "attendance_occurrences": occurrences,
        "attendance_selected_occurrence_id": selected["id"],
        "attendance_selected_occurrence": selected,
        "attendance_report": report,
        "attendance_open_faces": faces,
    }


def _former_members(session: Session, entity_id: int, consented: set[int], embeddings: dict[int, int]) -> list[dict]:
    """Ex-membros (vinculo inativo) que ainda tem dados de presenca na entidade: so para o apagamento RGPD."""
    with_data = union(
        select(FaceConsent.member_id).where(FaceConsent.entity_id == entity_id),
        select(FaceEmbedding.member_id).where(FaceEmbedding.entity_id == entity_id),
        select(AttendanceRecord.member_id).where(AttendanceRecord.entity_id == entity_id),
    )
    return [
        {"id": member_id, "name": name, "email": email, "has_consent": member_id in consented,
         "embeddings": int(embeddings.get(member_id, 0))}
        for member_id, name, email in session.execute(
            select(Member.id, Member.full_name, Member.email)
            .join(MemberEntity, MemberEntity.member_id == Member.id)
            .where(
                MemberEntity.entity_id == entity_id,
                MemberEntity.status != "active",
                Member.id.in_(with_data),
            )
            .order_by(Member.full_name, Member.email)
        )
    ]


# ###################################################################################
# (2) CONTEXTO DAS ABAS
# ###################################################################################


def build_attendance_context(
    session: Session,
    *,
    entity_id: int | None,
    is_admin: bool,
    edit_service_id: str = "",
    occurrence_id: str = "",
    include_open_faces: bool = True,
    include_report: bool = True,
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
    alert_admins = entity_admin_member_ids(session, entity_id=entity_id, member_ids=[m["id"] for m in members])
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
        "attendance_alert_candidates": [m for m in members if m["id"] in alert_admins],
        "attendance_former_members": _former_members(session, entity_id, consented, embeddings),
        "attendance_weekdays": WEEKDAYS,
        "attendance_report_built": include_report,
        **(_report_context(session, entity_id, occurrence_id, include_open_faces) if include_report else {}),
    }


def build_attendance_page_context(
    session: Session,
    *,
    query: Mapping[str, str],
    request_session: MutableMapping[str, Any],
    entity_id: int | None,
    is_admin: bool,
    has_menu: bool,
    menu_key: str,
    support_read_only: bool,
    user_id: int | None = None,
) -> dict:
    """Contexto Presencas do /users/new. Relatorio e recortes so com o menu Presencas aberto:
    sao pesados (ausencias seguidas por membro) e os recortes nao devem ir para o HTML de outros menus."""
    ctx = (
        build_attendance_context(
            session,
            entity_id=entity_id,
            is_admin=is_admin,
            edit_service_id=query.get("attendance_service", ""),
            occurrence_id=query.get("occurrence", ""),
            include_report=menu_key == "presencas",
            # Recortes de rostos so para o admin da propria entidade, nunca para o suporte em leitura.
            include_open_faces=not support_read_only,
        )
        if has_menu
        else {}
    )
    ctx["attendance_can_edit"] = bool(ctx.get("attendance_is_admin")) and not support_read_only
    ctx["attendance_device_token"] = take_device_token(request_session)
    ctx["attendance_success"] = query.get("attendance_success", "")
    ctx["attendance_error"] = query.get("attendance_error", "")
    # Bloco "Reconhecimento facial" do Meu perfil: nunca numa sessao de suporte (o Owner nao age pelo membro).
    support_session = support_read_only or request_session.get("support_link_entity_id") is not None
    ctx["attendance_my_consent"] = (
        None
        if support_session or user_id is None
        else build_my_consent_context(session, entity_id=entity_id, user_id=user_id)
    )
    return ctx


def my_member_id(session: Session, *, user_id: int, entity_id: int | None, active_only: bool = True) -> int | None:
    """Membro do utilizador vinculado a entidade; o id vem sempre do utilizador, nunca do formulario.
    active_only=False aceita vinculo inativo: revogar tem de continuar possivel para o ex-membro (RGPD art. 7.3)."""
    if entity_id is None:
        return None
    query = (
        select(MemberEntity.member_id)
        .join(User, User.member_id == MemberEntity.member_id)
        .where(User.id == user_id, MemberEntity.entity_id == entity_id)
    )
    if active_only:
        query = query.where(MemberEntity.status == "active")
    return session.scalars(query).first()


def count_member_embeddings(session: Session, *, entity_id: int, member_id: int) -> int:
    return session.scalar(
        select(func.count()).where(FaceEmbedding.entity_id == entity_id, FaceEmbedding.member_id == member_id)
    )


def build_my_consent_context(session: Session, *, entity_id: int | None, user_id: int) -> dict | None:
    """mode "full": termo, Aceitar/selfie e Revogar (modulo ligado, termo e vinculo ativo).
    mode "revoke": so estado e Revogar, sempre que houver consentimento ativo ou assinaturas faciais.
    None: nada a mostrar."""
    member_id = my_member_id(session, user_id=user_id, entity_id=entity_id, active_only=False)
    if member_id is None:
        return None
    cfg = session.get(AttendanceSettings, entity_id)
    consent = get_active_consent(session, entity_id=entity_id, member_id=member_id)
    embeddings = count_member_embeddings(session, entity_id=entity_id, member_id=member_id)
    full = (
        cfg is not None
        and cfg.enabled
        and bool((cfg.consent_term_text or "").strip())
        and my_member_id(session, user_id=user_id, entity_id=entity_id) is not None
    )
    if not full and consent is None and not embeddings:
        return None
    return {
        "mode": "full" if full else "revoke",
        "term_text": cfg.consent_term_text.strip() if full else "",
        "term_version": cfg.consent_term_version if full else None,
        "active": consent is not None,
        "since": _lisbon(consent.granted_at, "%d/%m/%Y") if consent else "",
        "consent_version": consent.term_version if consent else None,
        "newer_term": full and consent is not None and consent.term_version < cfg.consent_term_version,
        "embeddings": embeddings,
    }
