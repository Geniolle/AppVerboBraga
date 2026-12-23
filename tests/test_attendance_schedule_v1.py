"""Cultos, ocorrencias e janela de captura (Lisboa -> UTC)."""

from __future__ import annotations

from datetime import date, datetime, time, timezone

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity
from appgenesis.models.attendance import AttendanceOccurrence
from appgenesis.services.attendance_schedule import (
    ensure_occurrences_for_date,
    find_occurrence_for_detection,
    list_occurrences_for_agent,
    save_service,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = Session(engine, autoflush=False)
    session.add_all([Entity(id=1, name="Verbo Braga", is_active=True), Entity(id=2, name="Outra", is_active=True)])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _svc(name="Culto", weekday=6, cs=(9, 30), ce=(10, 30), **extra):
    data = {
        "name": name,
        "weekday": weekday,
        "start_time": time(cs[0], cs[1]),
        "end_time": time(ce[0] + 1, ce[1]),
        "capture_start": time(*cs),
        "capture_end": time(*ce),
    }
    data.update(extra)
    return data


def _utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


SUNDAY = date(2027, 1, 10)


def test_ensure_is_idempotent(db):
    save_service(db, entity_id=1, data=_svc())
    first = ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    second = ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    assert len(first) == len(second) == 1
    assert len(db.scalars(select(AttendanceOccurrence)).all()) == 1


def test_two_services_same_day_route_by_window(db):
    save_service(db, entity_id=1, data=_svc("Manha", cs=(9, 30), ce=(10, 30)))
    second = save_service(db, entity_id=1, data=_svc("Tarde", cs=(11, 0), ce=(12, 0)))
    ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    occ = find_occurrence_for_detection(db, entity_id=1, detected_at=_utc(2027, 1, 10, 11, 15))
    assert occ is not None and occ.service_id == second.id


def test_detection_outside_windows_is_none(db):
    save_service(db, entity_id=1, data=_svc())
    ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    assert find_occurrence_for_detection(db, entity_id=1, detected_at=_utc(2027, 1, 10, 8, 0)) is None
    assert find_occurrence_for_detection(db, entity_id=1, detected_at=_utc(2027, 1, 10, 10, 31)) is None


def test_naive_detected_at_treated_as_utc(db):
    save_service(db, entity_id=1, data=_svc())
    ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    assert find_occurrence_for_detection(db, entity_id=1, detected_at=datetime(2027, 1, 10, 10, 0)) is not None


def test_window_uses_lisbon_time_across_dst(db):
    save_service(db, entity_id=1, data=_svc(weekday=6, cs=(10, 0), ce=(11, 0)))
    summer = ensure_occurrences_for_date(db, entity_id=1, day=date(2027, 3, 28))[0]
    assert summer.capture_start_at.replace(tzinfo=None) == datetime(2027, 3, 28, 9, 0)
    assert summer.ends_at.replace(tzinfo=None) == datetime(2027, 3, 28, 11, 0)  # end_time 12:00 Lisboa
    winter = ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)[0]
    assert winter.capture_start_at.replace(tzinfo=None) == datetime(2027, 1, 10, 10, 0)


def test_other_entity_occurrence_not_found(db):
    save_service(db, entity_id=1, data=_svc())
    ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    assert find_occurrence_for_detection(db, entity_id=2, detected_at=_utc(2027, 1, 10, 10, 0)) is None
    assert ensure_occurrences_for_date(db, entity_id=2, day=SUNDAY) == []


def test_one_off_inactive_and_weekday_filters(db):
    save_service(db, entity_id=1, data=_svc("Avulso", weekday=None, service_date=SUNDAY))
    save_service(db, entity_id=1, data=_svc("Inativo", active=False))
    save_service(db, entity_id=1, data=_svc("Segunda", weekday=0))
    occs = ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    assert len(occs) == 1
    rows = list_occurrences_for_agent(db, entity_id=1, day=SUNDAY)
    assert rows[0]["service_name"] == "Avulso"
    assert rows[0]["capture_start_at"] == "2027-01-10T09:30:00+00:00"


def test_save_service_validation_and_update(db):
    with pytest.raises(ValueError, match="início"):
        save_service(db, entity_id=1, data=_svc(start_time=time(12, 0), end_time=time(11, 0)))
    with pytest.raises(ValueError, match="captura"):
        save_service(db, entity_id=1, data=_svc(capture_start=time(11, 0), capture_end=time(10, 0)))
    with pytest.raises(ValueError):
        save_service(db, entity_id=1, data=_svc(service_date=SUNDAY))
    with pytest.raises(ValueError, match="nome"):
        save_service(db, entity_id=1, data=_svc(name=" "))
    svc = save_service(db, entity_id=1, data=_svc())
    upd = save_service(db, entity_id=1, data={**_svc("Novo"), "id": svc.id})
    assert upd.id == svc.id and upd.name == "Novo"
    with pytest.raises(LookupError):
        save_service(db, entity_id=2, data={**_svc(), "id": svc.id})


def test_capture_end_at_most_30_min_after_service_end(db):
    late = _svc(start_time=time(10, 0), end_time=time(12, 0), capture_start=time(9, 45), capture_end=time(12, 31))
    with pytest.raises(ValueError, match="30 minutos"):
        save_service(db, entity_id=1, data=late)
    ok = save_service(db, entity_id=1, data={**late, "capture_end": time(12, 30)})
    with pytest.raises(ValueError, match="30 minutos"):
        save_service(db, entity_id=1, data={"id": ok.id, "end_time": time(11, 0)})


def test_ensure_refreshes_future_open_occurrence_after_edit(db):
    svc = save_service(db, entity_id=1, data=_svc(cs=(9, 30), ce=(10, 30)))
    ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    save_service(db, entity_id=1, data={**_svc(cs=(14, 0), ce=(15, 0)), "id": svc.id})
    occ = ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY, now=_utc(2027, 1, 1))[0]
    assert occ.capture_start_at.replace(tzinfo=None) == datetime(2027, 1, 10, 14, 0)
    assert find_occurrence_for_detection(db, entity_id=1, detected_at=_utc(2027, 1, 10, 14, 30)) is not None
    assert find_occurrence_for_detection(db, entity_id=1, detected_at=_utc(2027, 1, 10, 10, 0)) is None


def test_ensure_does_not_rewrite_past_occurrence(db):
    svc = save_service(db, entity_id=1, data=_svc(cs=(9, 30), ce=(10, 30)))
    ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    save_service(db, entity_id=1, data={**_svc(cs=(14, 0), ce=(15, 0)), "id": svc.id})
    occ = ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY, now=_utc(2027, 1, 11))[0]
    assert occ.capture_start_at.replace(tzinfo=None) == datetime(2027, 1, 10, 9, 30)


def test_deactivated_service_not_detected_nor_listed(db):
    svc = save_service(db, entity_id=1, data=_svc())
    ensure_occurrences_for_date(db, entity_id=1, day=SUNDAY)
    save_service(db, entity_id=1, data={"id": svc.id, "active": False})
    assert find_occurrence_for_detection(db, entity_id=1, detected_at=_utc(2027, 1, 10, 10, 0)) is None
    assert list_occurrences_for_agent(db, entity_id=1, day=SUNDAY) == []
