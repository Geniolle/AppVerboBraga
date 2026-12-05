"""Presencas: relatorio de uma ocorrencia e contagem de ausencias seguidas."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models.attendance import (
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceSettings,
    OpenFace,
)
from appgenesis.models.member import Member, MemberEntity


def expected_member_ids(session: Session, *, entity_id: int, on: date) -> set[int]:
    rows = session.scalars(
        select(MemberEntity.member_id)
        .join(Member, Member.id == MemberEntity.member_id)
        .where(
            MemberEntity.entity_id == entity_id,
            MemberEntity.status == "active",
            MemberEntity.track_attendance.is_(True),
            Member.member_status == "active",
            (MemberEntity.entry_date.is_(None)) | (MemberEntity.entry_date <= on),
        )
    )
    return set(rows)


def absence_streak(session: Session, *, entity_id: int, member_id: int, up_to_occurrence_id: int) -> int:
    current = session.get(AttendanceOccurrence, up_to_occurrence_id)
    if current is None or current.entity_id != entity_id:
        return 0
    entry_date = session.scalar(
        select(MemberEntity.entry_date).where(
            MemberEntity.entity_id == entity_id, MemberEntity.member_id == member_id
        )
    )
    stmt = select(AttendanceOccurrence).where(
        AttendanceOccurrence.entity_id == entity_id,
        AttendanceOccurrence.capture_start_at <= current.capture_start_at,
        (AttendanceOccurrence.status.in_(("em_revisao", "concluido")))
        | (AttendanceOccurrence.id == current.id),
    )
    if entry_date is not None:
        stmt = stmt.where(AttendanceOccurrence.occurrence_date >= entry_date)
    occurrences = session.scalars(stmt.order_by(AttendanceOccurrence.capture_start_at.desc())).all()
    present_in = set(
        session.scalars(
            select(AttendanceRecord.occurrence_id).where(
                AttendanceRecord.entity_id == entity_id,
                AttendanceRecord.member_id == member_id,
                AttendanceRecord.occurrence_id.in_([o.id for o in occurrences]),
            )
        )
    )
    streak = 0
    for occ in occurrences:
        if occ.id in present_in:
            break
        streak += 1
    return streak


def has_detections(session: Session, *, occurrence_id: int) -> bool:
    """Houve alguma presenca ou rosto (qualquer estado) nesta ocorrencia? Se nao, camara/agente parados."""
    return any(
        session.scalar(select(model.id).where(model.occurrence_id == occurrence_id).limit(1)) is not None
        for model in (AttendanceRecord, OpenFace)
    )


def _iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def build_occurrence_report(session: Session, *, entity_id: int, occurrence_id: int) -> dict:
    occ = session.get(AttendanceOccurrence, occurrence_id)
    if occ is None or occ.entity_id != entity_id:
        raise LookupError("Ocorrência não encontrada.")
    settings_row = session.get(AttendanceSettings, entity_id)
    threshold = settings_row.absence_streak_threshold if settings_row else 2

    records = {
        r.member_id: r
        for r in session.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.entity_id == entity_id, AttendanceRecord.occurrence_id == occ.id
            )
        )
    }
    expected = expected_member_ids(session, entity_id=entity_id, on=occ.occurrence_date)
    members = {
        m.id: m
        for m in session.scalars(select(Member).where(Member.id.in_(expected | set(records))))
    }

    def base(mid: int) -> dict:
        m = members[mid]
        return {"member_id": mid, "name": m.full_name, "email": m.email}

    present = [
        {**base(mid), "detected_at": _iso_utc(rec.detected_at), "source": rec.source}
        for mid, rec in records.items()
        if mid in members
    ]
    present.sort(key=lambda d: d["name"].lower())

    not_detected = []
    flagged = []
    for mid in expected - set(records):
        not_detected.append(base(mid))
        streak = absence_streak(
            session, entity_id=entity_id, member_id=mid, up_to_occurrence_id=occ.id
        )
        if streak >= threshold:
            flagged.append({**base(mid), "streak": streak})
    not_detected.sort(key=lambda d: d["name"].lower())
    flagged.sort(key=lambda d: (-d["streak"], d["name"].lower()))

    open_faces_count = session.scalar(
        select(func.count())
        .select_from(OpenFace)
        .where(
            OpenFace.entity_id == entity_id,
            OpenFace.occurrence_id == occ.id,
            OpenFace.status == "aberto",
        )
    )
    return {
        "occurrence": {
            "id": occ.id,
            "service_id": occ.service_id,
            "occurrence_date": occ.occurrence_date.isoformat(),
            "status": occ.status,
            "alert_sent_at": occ.alert_sent_at.isoformat() if occ.alert_sent_at else None,
            "review_completed_at": occ.review_completed_at.isoformat() if occ.review_completed_at else None,
        },
        "present": present,
        "not_detected": not_detected,
        "flagged": flagged,
        "open_faces_count": open_faces_count or 0,
        "no_detections": not has_detections(session, occurrence_id=occ.id),
        "threshold": threshold,
    }
