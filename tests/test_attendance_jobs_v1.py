"""Presencas: job periodico (revisao, alerta automatico, purga)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity
from appgenesis.models.attendance import (
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
    OpenFace,
)
from appgenesis.models.member import Member
from appgenesis.services import attendance_jobs
from appgenesis.services.attendance_jobs import run_attendance_tick

UTC = timezone.utc
SUNDAY = date(2026, 1, 4)  # Lisboa == UTC em janeiro; culto termina as 12:00


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk(c, _r):
        c.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    s = Session(engine, autoflush=False)
    s.add_all([Entity(id=1, name="A", is_active=True), Entity(id=2, name="B", is_active=True)])
    s.flush()
    for eid in (1, 2):
        s.add(AttendanceService(entity_id=eid, name="Culto", weekday=6, start_time=time(10), end_time=time(12),
                                capture_start=time(9), capture_end=time(11)))
    s.add(AttendanceSettings(entity_id=1, enabled=True))
    s.add(AttendanceSettings(entity_id=2, enabled=False))
    s.commit()
    yield s
    s.close()
    engine.dispose()


@pytest.fixture()
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(attendance_jobs, "send_absence_alert", lambda s, **k: calls.append(k["occurrence_id"]) or 0)
    return calls


def _occ(db, *, entity=1):
    return db.scalar(select(AttendanceOccurrence).where(AttendanceOccurrence.entity_id == entity))


def _at(h, m, day=SUNDAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=UTC)


NEXT_DAY = SUNDAY + timedelta(days=1)


def test_tick_moves_to_review_30_min_after_end(db, sent):
    run_attendance_tick(db, now=_at(12, 29))
    assert _occ(db).status == "aberto"
    run_attendance_tick(db, now=_at(12, 30))
    assert _occ(db).status == "em_revisao"
    assert sent == []  # revisao pendente: nao alerta no mesmo tick


def test_tick_sends_after_review_completed(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    run_attendance_tick(db, now=_at(12, 35))
    assert sent == []
    occ = _occ(db)
    occ.review_completed_at = _at(12, 36)
    db.commit()
    run_attendance_tick(db, now=_at(12, 40))
    assert sent == [occ.id]


def _detect(db, occ, member_id=1):
    db.add(Member(id=member_id, full_name="M", primary_phone="912345678", email=f"m{member_id}@x.pt",
                  member_status="active"))
    db.flush()
    db.add(AttendanceRecord(entity_id=occ.entity_id, occurrence_id=occ.id, member_id=member_id, source="facial",
                            detected_at=_at(10, 0)))
    db.commit()


def test_tick_auto_sends_next_day_noon_lisbon(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    _detect(db, _occ(db))
    run_attendance_tick(db, now=_at(11, 59, NEXT_DAY))
    assert sent == []
    run_attendance_tick(db, now=_at(12, 0, NEXT_DAY))
    assert sent == [_occ(db).id]


def test_tick_skips_disabled_entities(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    assert _occ(db, entity=2) is None


def test_tick_does_not_resend_alert_after_late_record(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    occ = _occ(db)
    occ.alert_sent_at = _at(12, 31)
    occ.status = "concluido"
    db.add(Member(id=1, full_name="M", primary_phone="912345678", email="m@x.pt", member_status="active"))
    db.flush()
    db.add(AttendanceRecord(entity_id=1, occurrence_id=occ.id, member_id=1, source="facial",
                            detected_at=_at(13, 0)))
    db.commit()
    run_attendance_tick(db, now=_at(12, 0, NEXT_DAY))
    assert sent == []


def test_tick_purges_records_older_than_24_months(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    occ = _occ(db)
    for mid in (1, 2):
        db.add(Member(id=mid, full_name="M", primary_phone="912345678", email=f"m{mid}@x.pt", member_status="active"))
    db.flush()
    for mid, when in ((1, datetime(2024, 1, 3, 23, 0, tzinfo=UTC)), (2, datetime(2024, 1, 4, 1, 0, tzinfo=UTC))):
        db.add(AttendanceRecord(entity_id=1, occurrence_id=occ.id, member_id=mid, source="facial", detected_at=when))
    db.commit()
    result = run_attendance_tick(db, now=_at(13, 0))
    assert len(db.scalars(select(AttendanceRecord.id)).all()) == 1
    assert result["records_purged"] == 1


def test_tick_feb_29_cutoff_uses_feb_28(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    occ = _occ(db)
    db.add(Member(id=1, full_name="M", primary_phone="912345678", email="m@x.pt", member_status="active"))
    db.flush()
    db.add(AttendanceRecord(entity_id=1, occurrence_id=occ.id, member_id=1, source="facial",
                            detected_at=datetime(2026, 2, 27, 12, 0, tzinfo=UTC)))
    db.commit()
    assert run_attendance_tick(db, now=datetime(2028, 2, 29, 12, 0, tzinfo=UTC))["records_purged"] == 1


def test_tick_isolates_entity_errors(db, sent, monkeypatch):
    db.get(AttendanceSettings, 2).enabled = True
    db.commit()
    real = attendance_jobs.ensure_occurrences_for_date

    def boom(session, *, entity_id, **k):
        if entity_id == 1:
            raise RuntimeError("x")
        return real(session, entity_id=entity_id, **k)

    monkeypatch.setattr(attendance_jobs, "ensure_occurrences_for_date", boom)
    result = run_attendance_tick(db, now=_at(12, 30))
    assert result["errors"] == 1
    assert _occ(db, entity=2).status == "em_revisao"


def test_tick_auto_alert_skipped_when_camera_silent(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    run_attendance_tick(db, now=_at(12, 0, NEXT_DAY))
    assert sent == []  # nenhuma detecao: camara/agente parado, nao alerta toda a gente
    occ = _occ(db)
    assert occ.alert_sent_at is not None and occ.status == "concluido"
    run_attendance_tick(db, now=_at(12, 5, NEXT_DAY))
    assert sent == []


def test_tick_auto_alert_sent_when_only_open_faces(db, sent):
    run_attendance_tick(db, now=_at(12, 30))
    occ = _occ(db)
    db.add(OpenFace(entity_id=1, occurrence_id=occ.id, status="ignorado", expires_at=_at(0, 0, SUNDAY + timedelta(days=8))))
    db.commit()
    run_attendance_tick(db, now=_at(12, 0, NEXT_DAY))
    assert sent == [occ.id]


def test_tick_purges_for_disabled_entities_and_despite_errors(db, sent, monkeypatch):
    db.add(AttendanceOccurrence(id=50, entity_id=2, service_id=2, occurrence_date=date(2023, 1, 1),
                                capture_start_at=_at(9, 0), capture_end_at=_at(11, 0), ends_at=_at(12, 0)))
    db.add(Member(id=7, full_name="M", primary_phone="912345678", email="m7@x.pt", member_status="active"))
    db.flush()
    db.add(AttendanceRecord(entity_id=2, occurrence_id=50, member_id=7, source="facial",
                            detected_at=datetime(2023, 1, 1, 10, 0, tzinfo=UTC)))
    db.add(OpenFace(entity_id=2, occurrence_id=50, status="aberto", expires_at=datetime(2023, 1, 9, tzinfo=UTC)))
    db.commit()

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(attendance_jobs, "ensure_occurrences_for_date", boom)
    result = run_attendance_tick(db, now=_at(12, 30))
    assert result["errors"] == 1
    assert (result["records_purged"], result["open_faces_purged"]) == (1, 1)
    assert db.scalars(select(AttendanceRecord.id)).all() == []
    assert db.scalars(select(OpenFace.id)).all() == []
