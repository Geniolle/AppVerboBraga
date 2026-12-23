"""Presencas: relatorio, ausencias seguidas e alerta WhatsApp."""

from __future__ import annotations

import dataclasses
import json
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity, User
from appgenesis.models.attendance import (
    AttendanceOccurrence,
    AttendanceRecord,
    AttendanceService,
    AttendanceSettings,
)
from appgenesis.models.member import Member, MemberEntity
from appgenesis.services import attendance_alerts, attendance_report as rep
from appgenesis.services import whatsapp

BASE = datetime(2026, 1, 4, 10, 0, tzinfo=timezone.utc)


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
    s.add(AttendanceService(id=1, entity_id=1, name="Culto", weekday=6, start_time=time(10), end_time=time(12),
                            capture_start=time(9), capture_end=time(11)))
    s.add(AttendanceSettings(entity_id=1, absence_streak_threshold=2))
    s.commit()
    yield s
    s.close()
    engine.dispose()


def _member(db, mid, *, entity=1, status="active", me_status="active", track=True, entry=None, phone="912345678"):
    db.add(Member(id=mid, full_name=f"Nome{mid}", primary_phone=phone, email=f"m{mid}@x.pt", member_status=status))
    db.flush()
    db.add(MemberEntity(member_id=mid, entity_id=entity, status=me_status, track_attendance=track, entry_date=entry))
    db.commit()


def _occ(db, n, *, status="em_revisao", entity=1):
    start = BASE + timedelta(days=7 * n)
    o = AttendanceOccurrence(
        id=n + 1, entity_id=entity, service_id=1, occurrence_date=(start + timedelta(hours=1)).date(),
        capture_start_at=start, capture_end_at=start + timedelta(hours=2), ends_at=start + timedelta(hours=2),
        status=status,
    )
    db.add(o)
    db.commit()
    return o


def _present(db, occ, mid):
    db.add(AttendanceRecord(entity_id=1, occurrence_id=occ.id, member_id=mid, source="facial",
                            detected_at=occ.capture_start_at))
    db.commit()


def test_expected_excludes_inactive_untracked_and_other_entity(db):
    _member(db, 1)
    _member(db, 2, status="inactive")
    _member(db, 3, me_status="inactive")
    _member(db, 4, track=False)
    _member(db, 5, entity=2)
    _member(db, 6, entry=date(2026, 6, 1))
    assert rep.expected_member_ids(db, entity_id=1, on=date(2026, 1, 4)) == {1}
    assert rep.expected_member_ids(db, entity_id=1, on=date(2026, 6, 1)) == {1, 6}


def test_streak_counts_consecutive_absences_only(db):
    _member(db, 1)
    occs = [_occ(db, n) for n in range(4)]
    _present(db, occs[1], 1)  # ausente, presente, ausente, ausente
    assert rep.absence_streak(db, entity_id=1, member_id=1, up_to_occurrence_id=occs[3].id) == 2
    assert rep.absence_streak(db, entity_id=1, member_id=1, up_to_occurrence_id=occs[1].id) == 0


def test_streak_ignores_unreviewed_and_before_entry(db):
    _member(db, 1, entry=date(2026, 1, 15))
    _occ(db, 0), _occ(db, 1), _occ(db, 2)  # 4, 11, 18 jan
    _occ(db, 3, status="aberto")
    cur = _occ(db, 4)
    assert rep.absence_streak(db, entity_id=1, member_id=1, up_to_occurrence_id=cur.id) == 2  # o2 + cur


def test_report_flags_at_threshold(db):
    _member(db, 1)
    _member(db, 2)
    _member(db, 3)
    o0, o1, o2 = _occ(db, 0), _occ(db, 1), _occ(db, 2)
    _present(db, o0, 2)
    _present(db, o2, 3)
    _present(db, o1, 3)
    r = rep.build_occurrence_report(db, entity_id=1, occurrence_id=o2.id)
    assert [p["member_id"] for p in r["present"]] == [3]
    assert r["present"][0]["source"] == "facial"
    assert sorted(d["member_id"] for d in r["not_detected"]) == [1, 2]
    # membro 1: ausente em 3 cultos (streak 3); membro 2: presente em o0, ausente em o1, o2 (streak 2)
    assert [(f["member_id"], f["streak"]) for f in r["flagged"]] == [(1, 3), (2, 2)]
    assert r["threshold"] == 2 and r["open_faces_count"] == 0


def test_report_below_threshold_not_flagged(db):
    _member(db, 1)
    o0, o1 = _occ(db, 0), _occ(db, 1)
    _present(db, o0, 1)
    r = rep.build_occurrence_report(db, entity_id=1, occurrence_id=o1.id)
    assert r["flagged"] == [] and len(r["not_detected"]) == 1


def test_report_wrong_entity(db):
    o = _occ(db, 0)
    with pytest.raises(LookupError):
        rep.build_occurrence_report(db, entity_id=2, occurrence_id=o.id)


def _alert_setup(db, monkeypatch, template="tpl"):
    monkeypatch.setattr(
        attendance_alerts, "settings",
        dataclasses.replace(attendance_alerts.settings, ATTENDANCE_WHATSAPP_TEMPLATE_NAME=template,
                            ATTENDANCE_WHATSAPP_TEMPLATE_LANGUAGE="pt_PT", APP_PUBLIC_URL="https://app.pt"),
    )
    _member(db, 1)
    _member(db, 2, phone="912000111")
    _member(db, 3, phone="")
    monkeypatch.setattr(attendance_alerts, "is_entity_admin_v1", lambda s, uid, email, eid: True)
    for mid in (1, 2, 3):  # destinatarios do alerta tem de ser admins da entidade
        db.add(User(id=100 + mid, member_id=mid, login_email=f"m{mid}@x.pt", password_hash="x",
                    system_type="owner", account_status="active"))
    db.get(AttendanceSettings, 1).alert_member_ids = json.dumps([2, 3])
    db.commit()
    _occ(db, 0)
    return _occ(db, 1)


def test_alert_never_includes_member_names(db, monkeypatch):
    cur = _alert_setup(db, monkeypatch)
    calls = []

    def fake(phone, name, lang, params):
        calls.append((phone, name, lang, params))
        return True, "id", ""

    assert attendance_alerts.send_absence_alert(db, entity_id=1, occurrence_id=cur.id, send=fake) == 1
    phone, name, lang, params = calls[0]
    assert phone == "351912000111" and name == "tpl" and lang == "pt_PT"
    assert params[1:] == ["3", "2", f"https://app.pt/users/new?menu=presencas&occurrence={cur.id}#presencas-relatorio-card"]
    assert params[0] == cur.occurrence_date.strftime("%d/%m/%Y")
    assert not any(f"Nome{i}" in p for p in params for i in (1, 2, 3))
    db.refresh(cur)
    assert cur.status == "concluido" and cur.alert_sent_at is not None


def test_alert_skips_recipient_no_longer_admin(db, monkeypatch):
    cur = _alert_setup(db, monkeypatch)
    db.get(User, 102).system_type = "default"
    db.commit()
    fake = lambda *a: pytest.fail("não devia enviar")  # noqa: E731
    assert attendance_alerts.send_absence_alert(db, entity_id=1, occurrence_id=cur.id, send=fake) == 0


def test_alert_sent_once(db, monkeypatch):
    cur = _alert_setup(db, monkeypatch)
    calls = []
    fake = lambda *a: calls.append(a) or (True, "id", "")  # noqa: E731
    attendance_alerts.send_absence_alert(db, entity_id=1, occurrence_id=cur.id, send=fake)
    assert attendance_alerts.send_absence_alert(db, entity_id=1, occurrence_id=cur.id, send=fake) == 0
    assert len(calls) == 1


def test_alert_concurrent_second_run_does_not_resend(db, monkeypatch):
    cur = _alert_setup(db, monkeypatch)
    db.get(AttendanceSettings, 1).alert_member_ids = json.dumps([1, 2])
    db.commit()
    calls, nested = [], []

    def fake(*args):
        calls.append(args)
        if len(calls) == 1:  # segunda execução entra a meio do primeiro envio
            with Session(db.get_bind()) as other:
                nested.append(
                    attendance_alerts.send_absence_alert(other, entity_id=1, occurrence_id=cur.id, send=fake)
                )
        return True, "id", ""

    assert attendance_alerts.send_absence_alert(db, entity_id=1, occurrence_id=cur.id, send=fake) == 2
    assert nested == [0]
    assert len(calls) == 2


def test_alert_without_template_not_marked(db, monkeypatch):
    cur = _alert_setup(db, monkeypatch, template="")
    fake = lambda *a: pytest.fail("não devia enviar")  # noqa: E731
    assert attendance_alerts.send_absence_alert(db, entity_id=1, occurrence_id=cur.id, send=fake) == 0
    db.refresh(cur)
    assert cur.alert_sent_at is None and cur.status == "em_revisao"


def test_alert_failure_still_marks(db, monkeypatch):
    cur = _alert_setup(db, monkeypatch)
    assert attendance_alerts.send_absence_alert(
        db, entity_id=1, occurrence_id=cur.id, send=lambda *a: (False, "", "erro")
    ) == 0
    db.refresh(cur)
    assert cur.alert_sent_at is not None


def test_alert_zero_flagged_concludes_without_sending(db, monkeypatch):
    cur = _alert_setup(db, monkeypatch)
    for mid in (1, 2, 3):
        _present(db, cur, mid)
    assert attendance_alerts.send_absence_alert(
        db, entity_id=1, occurrence_id=cur.id, send=lambda *a: pytest.fail("não devia enviar")
    ) == 0
    db.refresh(cur)
    assert cur.status == "concluido"


def test_send_whatsapp_template_payload(monkeypatch):
    sent = {}

    class R:
        is_success = True

        def json(self):
            return {"messages": [{"id": "wamid"}]}

    monkeypatch.setattr(whatsapp, "settings", dataclasses.replace(
        whatsapp.settings, WHATSAPP_ACCESS_TOKEN="t", WHATSAPP_PHONE_NUMBER_ID="p"))
    monkeypatch.setattr(whatsapp.httpx, "post", lambda url, **kw: sent.update(kw) or R())
    assert whatsapp.send_whatsapp_template("3519", "tpl", "pt_PT", ["a", "b"]) == (True, "wamid", "")
    assert sent["json"]["template"]["components"] == [
        {"type": "body", "parameters": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}
    ]
    whatsapp.send_whatsapp_template("3519", "tpl", "pt_PT", [])
    assert "components" not in sent["json"]["template"]
