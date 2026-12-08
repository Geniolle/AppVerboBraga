"""Presencas: alerta WhatsApp de ausencias (so contagem e link, nunca nomes)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings
from appgenesis.models.attendance import AttendanceOccurrence, AttendanceSettings
from appgenesis.models.member import Member, MemberEntity
from appgenesis.models.user import User
from appgenesis.services.attendance_report import build_occurrence_report
from appgenesis.services.permissions import is_entity_admin_v1
from appgenesis.services.whatsapp import normalize_whatsapp_recipient, send_whatsapp_template

logger = logging.getLogger(__name__)


def entity_admin_member_ids(session: Session, *, entity_id: int, member_ids) -> set[int]:
    """Membros com utilizador ativo que e admin da entidade: so eles abrem o link do relatorio."""
    ids = set(member_ids)
    if not ids:
        return set()
    users = session.execute(
        select(User.id, User.login_email, User.member_id).where(
            User.member_id.in_(ids),
            User.account_status == "active",
            func.lower(func.trim(User.system_type)).in_(("owner", "legado")),
        )
    ).all()
    return {int(mid) for uid, email, mid in users if is_entity_admin_v1(session, uid, email, entity_id)}


def _alert_recipients(session: Session, entity_id: int, raw_ids: str) -> list[tuple[int, str]]:
    try:
        ids = [int(i) for i in json.loads(raw_ids or "[]")]
    except (ValueError, TypeError):
        return []
    if not ids:
        return []
    rows = session.execute(
        select(Member.id, Member.primary_phone)
        .join(MemberEntity, MemberEntity.member_id == Member.id)
        .where(
            Member.id.in_(ids),
            MemberEntity.entity_id == entity_id,
            MemberEntity.status == "active",
        )
        .order_by(Member.id)
    ).all()
    admins = entity_admin_member_ids(session, entity_id=entity_id, member_ids=[mid for mid, _ in rows])
    out = []
    for mid, phone in rows:
        if mid not in admins:  # deixou de ser admin depois de escolhido
            continue
        normalized = normalize_whatsapp_recipient(phone or "")
        if normalized:
            out.append((mid, normalized))
    return out


def send_absence_alert(
    session: Session, *, entity_id: int, occurrence_id: int, send=send_whatsapp_template
) -> int:
    occ = session.get(AttendanceOccurrence, occurrence_id)
    if occ is None or occ.entity_id != entity_id:
        raise LookupError("Ocorrência não encontrada.")
    if occ.alert_sent_at is not None:
        return 0

    report = build_occurrence_report(session, entity_id=entity_id, occurrence_id=occurrence_id)
    flagged = len(report["flagged"])
    template = settings.ATTENDANCE_WHATSAPP_TEMPLATE_NAME
    if flagged and not template:
        logger.warning("Template WhatsApp de presenças não configurado; alerta não enviado.")
        return 0

    # Reclamo atómico antes de enviar: execuções concorrentes ou um crash não duplicam o alerta.
    claimed = session.execute(
        update(AttendanceOccurrence)
        .where(
            AttendanceOccurrence.id == occ.id,
            AttendanceOccurrence.entity_id == entity_id,
            AttendanceOccurrence.alert_sent_at.is_(None),
        )
        .values(alert_sent_at=datetime.now(timezone.utc), status="concluido")
    )
    session.commit()
    if claimed.rowcount != 1:
        return 0
    if not flagged:
        return 0

    link = f"{settings.APP_PUBLIC_URL}/users/new?menu=presencas&occurrence={occ.id}#presencas-relatorio-card"
    params = [
        occ.occurrence_date.strftime("%d/%m/%Y"),
        str(flagged),
        str(report["threshold"]),
        link,
    ]
    cfg = session.get(AttendanceSettings, entity_id)
    recipients = _alert_recipients(session, entity_id, cfg.alert_member_ids if cfg else "[]")
    if not recipients:
        logger.warning("Alerta de presenças sem destinatários válidos (ocorrência %s).", occ.id)
    sent = 0
    for member_id, phone in recipients:
        ok, _msg_id, error = send(phone, template, settings.ATTENDANCE_WHATSAPP_TEMPLATE_LANGUAGE, params)
        if ok:
            sent += 1
        else:
            logger.warning("Falha no alerta de presenças (membro %s): %s", member_id, error)
    return sent
