from datetime import date, datetime, time
from zoneinfo import ZoneInfo
import json

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models.entity import Entity
from appgenesis.models.sidebar_menu_setting import SidebarMenuSetting
from appgenesis.services.administrativo_seed_v1 import bind_agenda_target
from appgenesis.services.agenda_weekly_summary import select_next_department_meetings, next_calendar_week
from appgenesis.services.message_form import message_fields
from appgenesis.services.process_settings.normalizers import (
    menu_row_entity_id_v1, set_menu_request_entity_id_v1, _MENU_REQUEST_ENTITY_ID_V1,
)
from appgenesis.services.process_tabs import resolve_process_tabs_v1
from appgenesis.services.profile import get_hidden_process_targets_from_rules
from appgenesis.services.agenda_weekly_summary import scheduled_now


def test_fields_follow_entity_header_and_configured_labels():
    engine = create_engine("sqlite://")
    Entity.__table__.create(engine)
    SidebarMenuSetting.__table__.create(engine)
    with Session(engine) as db:
        for i, scope in [(1, "owner"), (2, "legado")]:
            db.add(Entity(id=i, name=scope, profile_scope=scope, is_active=True))
            config = {"additional_fields": [
                {"key": "custom_mensagens", "field_type": "header", "label": "Avisos"}]}
            if i == 2:
                config["local_process_fields"] = True
                config["process_visible_field_rows"] = []
                for key in ["access_token", "department_name", "intro_text"]:
                    field = "custom_wa_" + key
                    config["additional_fields"].append({
                        "key": field, "field_type": "text", "label": "Editado " + key,
                    })
                    config["process_visible_field_rows"].append({
                        "field_key": field, "header_key": "custom_mensagens"})
            db.add(SidebarMenuSetting(entity_id=i, menu_key="sessoes", menu_label="Definições",
                                      menu_config=json.dumps(config)))
        db.commit()
        assert message_fields(get_sidebar_menu_settings(db, 1), 1, {}, []) == []
        token = set_menu_request_entity_id_v1(2)
        try:
            assert menu_row_entity_id_v1(db, "sessoes") == 2
            fields = message_fields(get_sidebar_menu_settings(db, 2), 2, {}, [])
            assert [f["key"] for f in fields] == ["access_token", "department_name", "intro_text"]
            assert fields[0]["kind"] == "password" and not fields[0]["value"]
            assert fields[-1]["label"] == "Editado intro_text"
        finally:
            _MENU_REQUEST_ENTITY_ID_V1.reset(token)


def test_corrects_empty_header_without_changing_shared_configuration():
    target, trigger = "custom_departamento_alvo", "custom_tipo_de_agendamento"
    old = {"additional_fields": [{"key": target, "label": "Destino"}],
           "process_visible_field_rows": [
               {"field_key": trigger, "header_key": "custom_calendario"},
               {"field_key": target, "header_key": ""}]}
    cfg = bind_agenda_target(old, "Reunião")
    assert bind_agenda_target(cfg, "Reunião") == cfg
    assert old["process_visible_field_rows"][-1]["header_key"] == ""
    assert cfg["additional_fields"][0]["label"] == "Destino"
    assert [t.key for t in resolve_process_tabs_v1("agenda", [{"key": "agenda", **cfg}])] == ["custom_calendario"]
    assert get_hidden_process_targets_from_rules(cfg["subsequent_fields"], {trigger: "Evento"}) == {target}
    assert not get_hidden_process_targets_from_rules(cfg["subsequent_fields"], {trigger: "Reunião"})


def test_separate_delivery_and_timezone():
    settings = dict(enabled=True, test_recipient_phone="123", weekday=6, send_time="09:00")
    for month in (1, 7):
        now = datetime(2027, month, 4, 9, tzinfo=ZoneInfo("Europe/Lisbon"))
        from datetime import timedelta
        now += timedelta(days=(6 - now.weekday()) % 7)
        assert not scheduled_now(settings, now)
        active = dict(settings, scheduled_enabled=True, scheduled_recipient="456")
        assert scheduled_now(active, now)
        assert not scheduled_now(active, now.replace(minute=1))
        assert not scheduled_now(active, now + timedelta(days=1))
        start, end = next_calendar_week(now.date())
        assert (start - now.date()).days == 1 and (end - now.date()).days == 7


def test_excludes_past_hours_and_unrelated_departments():
    rows = [dict(state="ativo", record_id=str(i), values={
        "custom_tipo_de_agendamento": "Reunião", "custom_data_do_agendamento": "2027-01-03",
        "custom_hora_de_inicio": hour, "custom_departamento_alvo": department,
        "custom_titulo_da_agenda": "Teste",
    }) for i, (hour, department) in enumerate([("08:00", "A"), ("11:00", "Á"), ("12:00", "A")])]
    selected = select_next_department_meetings(
        rows, department_name="A", today=date(2027, 1, 3), current_time=time(10))
    assert [r["record_id"] for r in selected] == ["2"]
