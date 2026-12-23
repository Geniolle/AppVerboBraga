"""Presencas: tick periodico (criar ocorrencias, abrir revisao, alertar, purgar)."""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from appgenesis.models.attendance import AttendanceOccurrence, AttendanceRecord, AttendanceSettings
from appgenesis.services.attendance_alerts import send_absence_alert
from appgenesis.services.attendance_open_faces import purge_expired_open_faces
from appgenesis.services.attendance_report import has_detections
from appgenesis.services.attendance_schedule import LISBON, ensure_occurrences_for_date
from appgenesis.services.whatsapp import send_whatsapp_template

logger = logging.getLogger(__name__)

REVIEW_DELAY = timedelta(minutes=30)
RETENTION_YEARS = 2


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _retention_cutoff(now: datetime) -> datetime:
    day = now.astimezone(LISBON).date()
    try:
        cutoff = day.replace(year=day.year - RETENTION_YEARS)
    except ValueError:  # 29/02 -> 28/02
        cutoff = day.replace(year=day.year - RETENTION_YEARS, day=28)
    # shortcut: corte a meia-noite UTC do dia de corte em Lisboa; diferenca de ate 1h e irrelevante.
    return datetime.combine(cutoff, time.min, tzinfo=timezone.utc)


def _auto_send_at(occurrence_date: date) -> datetime:
    return datetime.combine(occurrence_date + timedelta(days=1), time(12), tzinfo=LISBON)


def _process_entity(session: Session, entity_id: int, now: datetime, send, counters: dict) -> None:
    ensure_occurrences_for_date(session, entity_id=entity_id, day=now.astimezone(LISBON).date(), now=now)

    for occ in session.scalars(
        select(AttendanceOccurrence).where(
            AttendanceOccurrence.entity_id == entity_id, AttendanceOccurrence.status == "aberto"
        )
    ).all():
        if now >= _utc(occ.ends_at) + REVIEW_DELAY:
            occ.status = "em_revisao"
            counters["moved_to_review"] += 1
    session.commit()

    for occ in session.scalars(
        select(AttendanceOccurrence).where(
            AttendanceOccurrence.entity_id == entity_id,
            AttendanceOccurrence.status == "em_revisao",
            AttendanceOccurrence.alert_sent_at.is_(None),
        )
    ).all():
        if occ.review_completed_at is not None:
            send_absence_alert(session, entity_id=entity_id, occurrence_id=occ.id, send=send)
            counters["alerts_processed"] += 1
        elif now >= _auto_send_at(occ.occurrence_date):
            if has_detections(session, occurrence_id=occ.id):
                send_absence_alert(session, entity_id=entity_id, occurrence_id=occ.id, send=send)
                counters["alerts_processed"] += 1
            else:
                _close_silent(session, entity_id, occ.id, now)
                counters["alerts_skipped"] += 1


def _close_silent(session: Session, entity_id: int, occurrence_id: int, now: datetime) -> None:
    """Camara/agente sem nenhuma detecao: o alerta automatico marcaria toda a gente como ausente.
    Fecha a ocorrencia sem enviar (mesmo reclamo atomico do envio: nao repete a cada tick)."""
    session.execute(
        update(AttendanceOccurrence)
        .where(
            AttendanceOccurrence.id == occurrence_id,
            AttendanceOccurrence.entity_id == entity_id,
            AttendanceOccurrence.alert_sent_at.is_(None),
        )
        .values(alert_sent_at=now, status="concluido")
    )
    session.commit()
    logger.warning(
        "Ocorrência %s (entidade %s) sem nenhuma deteção: alerta automático não enviado; verificar câmara e agente.",
        occurrence_id, entity_id,
    )


def _purge(session: Session, now: datetime, counters: dict) -> None:
    """Retencao para todas as entidades, com ou sem modulo ligado e antes de qualquer falha por entidade."""
    counters["open_faces_purged"] += purge_expired_open_faces(session, now=now)
    result = session.execute(
        delete(AttendanceRecord).where(AttendanceRecord.detected_at < _retention_cutoff(now)),
        execution_options={"synchronize_session": False},
    )
    session.commit()
    counters["records_purged"] += result.rowcount


def run_attendance_tick(session: Session, *, now: datetime, send=send_whatsapp_template) -> dict:
    now = _utc(now)
    counters = {
        "entities": 0,
        "moved_to_review": 0,
        "alerts_processed": 0,
        "alerts_skipped": 0,
        "open_faces_purged": 0,
        "records_purged": 0,
        "errors": 0,
    }
    try:
        _purge(session, now, counters)
    except Exception:
        session.rollback()
        counters["errors"] += 1
        logger.exception("Falha na purga de presenças.")
    entity_ids = session.scalars(
        select(AttendanceSettings.entity_id).where(AttendanceSettings.enabled.is_(True)).order_by(AttendanceSettings.entity_id)
    ).all()
    for entity_id in entity_ids:
        counters["entities"] += 1
        try:
            _process_entity(session, entity_id, now, send, counters)
        except Exception:
            session.rollback()
            counters["errors"] += 1
            logger.exception("Falha no tick de presenças (entidade %s).", entity_id)
    return counters
