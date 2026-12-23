"""Cultos, ocorrencias e janela de captura de presencas (horas locais de Lisboa, BD em UTC)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.attendance import AttendanceOccurrence, AttendanceService

LISBON = ZoneInfo("Europe/Lisbon")
MAX_CAPTURE_AFTER_END = timedelta(minutes=30)

_FIELDS = ("name", "weekday", "service_date", "start_time", "end_time", "capture_start", "capture_end", "active")


def _utc(day: date, local: time) -> datetime:
    return datetime.combine(day, local, tzinfo=LISBON).astimezone(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc) if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def save_service(session: Session, *, entity_id: int, data: dict) -> AttendanceService:
    row = None
    if data.get("id") is not None:
        row = session.scalar(
            select(AttendanceService).where(
                AttendanceService.id == int(data["id"]), AttendanceService.entity_id == entity_id
            )
        )
        if row is None:
            raise LookupError("Culto não encontrado.")
    values = {k: data[k] for k in _FIELDS if k in data}
    if row is None:
        values.setdefault("active", True)
    merged = {k: values[k] if k in values else getattr(row, k) for k in _FIELDS} if row else values

    name = str(merged.get("name") or "").strip()
    if not name:
        raise ValueError("Indique o nome do culto.")
    weekday, service_date = merged.get("weekday"), merged.get("service_date")
    if (weekday is None) == (service_date is None):
        raise ValueError("Indique o dia da semana ou uma data específica, mas não ambos.")
    if weekday is not None and not 0 <= int(weekday) <= 6:
        raise ValueError("Dia da semana inválido.")
    if not all(isinstance(merged.get(k), time) for k in ("start_time", "end_time", "capture_start", "capture_end")):
        raise ValueError("Indique as horas de início, fim e captura.")
    if merged["start_time"] >= merged["end_time"]:
        raise ValueError("A hora de início tem de ser anterior à hora de fim.")
    if merged["capture_start"] >= merged["capture_end"]:
        raise ValueError("O início da captura tem de ser anterior ao fim da captura.")
    # A revisao abre 30 min apos o fim do culto: captura mais tardia ficaria fora do relatorio.
    if datetime.combine(date.min, merged["capture_end"]) > datetime.combine(date.min, merged["end_time"]) + MAX_CAPTURE_AFTER_END:
        raise ValueError("O fim da captura não pode passar mais de 30 minutos do fim do culto.")

    values["name"] = name
    if row is None:
        row = AttendanceService(entity_id=entity_id, **values)
        session.add(row)
    else:
        for k, v in values.items():
            setattr(row, k, v)
    session.commit()
    return row


def ensure_occurrences_for_date(
    session: Session, *, entity_id: int, day: date, now: datetime | None = None
) -> list[AttendanceOccurrence]:
    now = _as_utc(now or datetime.now(timezone.utc))
    services = session.scalars(
        select(AttendanceService)
        .where(AttendanceService.entity_id == entity_id, AttendanceService.active.is_(True))
        .where((AttendanceService.weekday == day.weekday()) | (AttendanceService.service_date == day))
        .order_by(AttendanceService.id)
    ).all()
    out = []
    for svc in services:
        occ = session.scalar(
            select(AttendanceOccurrence).where(
                AttendanceOccurrence.service_id == svc.id, AttendanceOccurrence.occurrence_date == day
            )
        )
        if occ is None:
            occ = AttendanceOccurrence(
                entity_id=entity_id,
                service_id=svc.id,
                occurrence_date=day,
                capture_start_at=_utc(day, svc.capture_start),
                capture_end_at=_utc(day, svc.capture_end),
                ends_at=_utc(day, svc.end_time),
            )
            session.add(occ)
        elif occ.status == "aberto" and _as_utc(occ.capture_end_at) > now:
            # Reflete edicoes do culto ate a janela terminar.
            occ.capture_start_at = _utc(day, svc.capture_start)
            occ.capture_end_at = _utc(day, svc.capture_end)
            occ.ends_at = _utc(day, svc.end_time)
        out.append(occ)
    session.commit()
    return out


def find_occurrence_for_detection(
    session: Session, *, entity_id: int, detected_at: datetime
) -> AttendanceOccurrence | None:
    at = _as_utc(detected_at)
    return session.scalar(
        select(AttendanceOccurrence)
        .join(AttendanceService, AttendanceService.id == AttendanceOccurrence.service_id)
        .where(
            AttendanceService.active.is_(True),
            AttendanceOccurrence.entity_id == entity_id,
            AttendanceOccurrence.capture_start_at <= at,
            AttendanceOccurrence.capture_end_at >= at,
        )
        .order_by(AttendanceOccurrence.capture_start_at)
    )


def list_occurrences_for_agent(session: Session, *, entity_id: int, day: date) -> list[dict]:
    return [
        {
            "id": int(o.id),
            "service_name": svc.name,
            "capture_start_at": _as_utc(o.capture_start_at).isoformat(),
            "capture_end_at": _as_utc(o.capture_end_at).isoformat(),
        }
        for o, svc in session.execute(
            select(AttendanceOccurrence, AttendanceService)
            .join(AttendanceService, AttendanceService.id == AttendanceOccurrence.service_id)
            .where(
                AttendanceService.active.is_(True),
                AttendanceOccurrence.entity_id == entity_id,
                AttendanceOccurrence.occurrence_date == day,
            )
            .order_by(AttendanceOccurrence.capture_start_at)
        )
    ]
