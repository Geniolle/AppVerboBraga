from datetime import date

import pytest
from fastapi import HTTPException

from appgenesis.services.agenda_message_mapping import configured_summary
from appgenesis.services.agenda_weekly_summary import build_department_weekly_message
from appgenesis.services.whatsapp_settings import public_whatsapp_settings
from appgenesis.use_cases.message_values import persist_changes
from tests.test_whatsapp_settings import _session


################################################################################
# (1) CONFIGURAÇÃO LOCAL, PERMISSÕES E SUBSTITUIÇÃO LITERAL
################################################################################

KEY = "custom_assinatura"
HEADER = "custom_mensagens"


@pytest.fixture
def menu(monkeypatch):
    definition = dict(key="sessoes", process_additional_fields=[
        dict(key=HEADER, field_type="header", label="Mensagens"),
        dict(key=KEY, field_type="text", label="Assinatura"),
    ], process_visible_field_rows=[dict(field_key=KEY, header_key=HEADER)])
    monkeypatch.setattr("appgenesis.menu_settings.get_sidebar_menu_settings",
                        lambda session, active_entity_id: [definition] if active_entity_id == 10 else [])
    return definition


def test_variable_save_reopen_and_render(menu):
    engine, session = _session()
    try:
        persist_changes(session, 10, public_whatsapp_settings(session, 10), {
            KEY: "Equipa {titulo}", "intro_text": "Olá {custom_assinatura}",
            "item_text": "{titulo} {custom_assinatura}", "weekly_one": "{custom_assinatura}",
        })
        session.commit()
        settings = public_whatsapp_settings(session, 10)
        assert not public_whatsapp_settings(session, 11)["additional_values"]
        assert configured_summary(session, 11, settings) is None
        cfg = configured_summary(session, 10, settings)
        meetings = [dict(title="Culto", date=date.today(), time="09:00", location="Sala")]
        for weekly in (False, True):
            rendered = build_department_weekly_message(
                meetings, department_name="Equipa", config=cfg, intro_text=cfg["intro_text"], weekly_window=weekly,
            )
            assert rendered.count("Equipa {titulo}") == (3 if weekly else 2)
        menu["process_visible_field_rows"].clear()
        assert configured_summary(session, 10, settings) is None
    finally:
        session.close()
        engine.dispose()


@pytest.mark.parametrize("key", ["custom_wa_access_token", "custom_agenda_src_title", "custom_ausente", KEY])
def test_invalid_or_empty_variable_prevents_save(menu, key):
    engine, session = _session()
    try:
        with pytest.raises(HTTPException) as exc:
            persist_changes(session, 10, public_whatsapp_settings(session, 10),
                            {"preview_many": "{" + key + "}", key: "" if key == KEY else "x"})
        assert exc.value.status_code == 422
    finally:
        session.close()
        engine.dispose()


def test_visibility_and_rules(menu, monkeypatch):
    settings = dict(preview_one="{custom_assinatura}", additional_values={KEY: "Equipa"})
    monkeypatch.setattr("appgenesis.services.access_filter.hidden_tab_keys_v1", lambda *a, **kw: set())
    monkeypatch.setattr("appgenesis.services.access_filter.object_field_levels_v1", lambda *a, **kw: {})
    assert configured_summary(object(), 10, settings, user_id=9) is None
    menu["process_subsequent_fields"] = [dict(trigger_field="custom_flag", operator="equals",
                                              trigger_value="true", field_key=KEY, effect="show")]
    assert configured_summary(None, 10, settings) is None
    menu["process_subsequent_fields"] = []
    menu["process_additional_fields"][1]["field_type"] = "phone"
    assert configured_summary(None, 10, settings) is None
