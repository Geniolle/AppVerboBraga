from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from appgenesis.services.entity_menu_data import get_entity_menu_data
from appgenesis.services.whatsapp_settings import (
    claim_weekly_message_slot,
    finish_weekly_message_slot,
    public_whatsapp_settings,
    save_whatsapp_settings,
    whatsapp_credentials_for_entity,
)


def _session():
    engine = create_engine("sqlite://")
    session = Session(engine)
    session.execute(
        text(
            "CREATE TABLE entity_menu_data (entity_id INTEGER NOT NULL, menu_key VARCHAR(80) NOT NULL, "
            "data_key VARCHAR(80) NOT NULL, data TEXT, updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "PRIMARY KEY (entity_id, menu_key, data_key))"
        )
    )
    session.execute(
        text(
            "CREATE TABLE departments (id INTEGER PRIMARY KEY, entity_id INTEGER NOT NULL, "
            "name VARCHAR(150) NOT NULL, is_active BOOLEAN NOT NULL)"
        )
    )
    session.execute(text("INSERT INTO departments (id, entity_id, name, is_active) VALUES (1, 10, 'Pastoreio', 1)"))
    session.commit()
    return engine, session


def test_saves_tenant_credentials_encrypted_and_hides_token_from_page_data():
    engine, session = _session()
    try:
        saved = save_whatsapp_settings(
            session,
            entity_id=10,
            enabled=True,
            department_name="Pastoreio",
            phone_number_id="1234567890",
            graph_api_version="v22.0",
            template_name="agenda_semanal",
            template_language="pt_PT",
            test_recipient_phone="+351912345678",
            intro_text="Aviso pastoral",
            access_token="tenant-secret-token",
            clear_access_token=False,
        )
        session.commit()

        assert saved["token_configured"] is True
        assert "access_token" not in saved
        stored = get_entity_menu_data(session, 10, "sessoes", "whatsapp_settings", {})
        assert stored["access_token_encrypted"] != "tenant-secret-token"
        assert public_whatsapp_settings(session, 10)["test_recipient_phone"] == "351912345678"
        assert whatsapp_credentials_for_entity(session, 10)["access_token"] == "tenant-secret-token"
        assert public_whatsapp_settings(session, 11)["token_configured"] is False
    finally:
        session.close()
        engine.dispose()


def test_rejects_department_from_another_tenant():
    engine, session = _session()
    try:
        with pytest.raises(HTTPException) as error:
            save_whatsapp_settings(
                session,
                entity_id=11,
                enabled=False,
                department_name="Pastoreio",
                phone_number_id="",
                graph_api_version="v22.0",
                template_name="",
                template_language="pt_PT",
                test_recipient_phone="",
                intro_text="",
                access_token="",
                clear_access_token=False,
            )
        assert error.value.status_code == 422
    finally:
        session.close()
        engine.dispose()


def test_weekly_delivery_slot_is_claimed_once_per_entity_and_week():
    engine, session = _session()
    try:
        assert claim_weekly_message_slot(session, 10, "2027-01-04") is True
        assert claim_weekly_message_slot(session, 10, "2027-01-04") is False
        finish_weekly_message_slot(session, 10, "2027-01-04", accepted=True)
        assert claim_weekly_message_slot(session, 10, "2027-01-04") is False
        assert claim_weekly_message_slot(session, 11, "2027-01-04") is True
        assert claim_weekly_message_slot(session, 10, "2027-01-11") is True
    finally:
        session.close()
        engine.dispose()

################################################################################
# (4) CAMPOS CONFIGURÁVEIS DA ENTIDADE
################################################################################

def test_additional_values_roundtrip_isolated_without_overwriting_credentials():
    from appgenesis.use_cases.message_values import persist_changes

    engine, session = _session()
    try:
        def save(changes):
            persist_changes(session, 10, public_whatsapp_settings(session, 10), changes)
            session.commit()
        save({"custom_assinatura": "Equipa", "access_token": "fixture",
              "custom_inativo": "preservar", "custom_numero": "123"})
        save({"custom_assinatura": "Equipa atualizada", "access_token": ""})
        values = public_whatsapp_settings(session, 10)
        assert values["additional_values"] == {
            "custom_assinatura": "Equipa atualizada", "custom_inativo": "preservar", "custom_numero": "123",
        }
        assert "fixture" not in repr(values)
        assert whatsapp_credentials_for_entity(session, 10)["access_token"] == "fixture"
        assert not public_whatsapp_settings(session, 11)["additional_values"]
    finally:
        session.close()
        engine.dispose()


def test_dynamic_fields_validate_scope_types_and_required():
    from starlette.datastructures import FormData

    from appgenesis.use_cases.message_values import validated_changes

    key = "custom_assinatura"
    field = dict(source_key=key, key=key, kind="text", label="Assinatura", value="old", required=True, maxlength=6)

    def validate(items, **overrides):
        return validated_changes([{**field, **overrides}], FormData(items), [], False)

    assert validate({key: "Sim"}) == {key: "Sim"}
    assert validate({key: "Sim"}, readonly=True) == {}
    assert validate({}, kind="flag", required=False) == {key: False}
    for data in ({key: ""}, {key: "demasiado"}, {"access_token": "x"}, {"clear_access_token": "true"},
                 {"custom_outro": "x"}, [(key, "a"), (key, "b")]):
        with pytest.raises(HTTPException):
            validate(data)
    for kind in ("number", "time", "date", "flag", "list"):
        with pytest.raises(HTTPException):
            validate({key: "abc"}, kind=kind, options=[])


def test_new_menu_field_uses_its_key_and_render_metadata():
    from pathlib import Path
    from jinja2 import Environment
    from appgenesis.services.message_form import message_fields

    raw = "custom_assinatura"
    menus = [{
        "key": "sessoes",
        "process_additional_fields": [
            {"key": "custom_mensagens", "field_type": "header", "label": "Mensagens"},
            {"key": "custom_grupo", "field_type": "group", "label": "Texto & envio"},
            {"key": raw, "field_type": "text", "label": "Assinatura", "is_required": True, "size": 45,
             "row_size": 4, "field_group": "custom_grupo"},
        ],
        "process_visible_field_rows": [{"field_key": raw, "header_key": "custom_mensagens"}],
    }]
    settings = {"additional_values": {raw: "Pastores & equipa"}}
    fields = message_fields(menus, 10, settings, [])
    assert len(fields) == 1
    assert fields[0]["key"] == raw and fields[0]["required"]
    template = Path("templates/new_user.html").read_text(encoding="utf-8")
    start = template.index("{% for field in messages_fields %}")
    fragment = template[start:template.index('<div class="form-actions">', start)]
    html = Environment(autoescape=True).from_string(fragment).render(messages_fields=fields)
    assert 'name="custom_assinatura"' in html and "Pastores &amp; equipa" in html
    assert 'maxlength="45"' in html and "required" in html
    assert 'data-row-size="4"' in html and 'data-field-group="custom_grupo"' in html
    assert 'data-field-group-label="Texto &amp; envio"' in html
    source = menus[0]["process_additional_fields"][-1]
    source.update(field_group="custom_mensagens", occupation="alone", row_size=0)
    fields = message_fields(menus, 10, settings, [])
    html = Environment(autoescape=True).from_string(fragment).render(messages_fields=fields)
    assert 'class="field full"' in html and "data-field-group" not in html

def test_save_and_reopen_from_configured_menu(monkeypatch):
    from starlette.datastructures import FormData

    from appgenesis.services.message_form import message_fields
    from appgenesis.use_cases.message_values import save_form

    key = "custom_assinatura"
    fields = [{"key": "custom_mensagens", "field_type": "header", "label": "Mensagens"},
              {"key": key, "field_type": "text", "label": "Assinatura", "size": 45}]
    menus = [{"key": "sessoes", "process_additional_fields": fields,
              "process_visible_field_rows": [{"field_key": key, "header_key": "custom_mensagens"}]}]
    monkeypatch.setattr("appgenesis.menu_settings.get_sidebar_menu_settings", lambda *a, **kw: menus)
    monkeypatch.setattr("appgenesis.services.access_filter.hidden_tab_keys_v1", lambda *a, **kw: set())
    levels = {key: True}
    monkeypatch.setattr("appgenesis.services.access_filter.object_field_levels_v1", lambda *a, **kw: levels)
    engine, session = _session()
    try:
        save_form(session, 10, 1, FormData({key: "Equipa"}))
        session.commit()
        fields[-1]["label"] = "Novo nome"
        levels[key] = False
        save_form(session, 10, 1, FormData({key: "alteração indevida"}))
        session.commit()
        result = message_fields(menus, 10, public_whatsapp_settings(session, 10), [], session=session, user_id=1)
        assert result[0]["label"] == "Novo nome"
        assert result[0]["readonly"] and result[0]["value"] == "Equipa"
        levels.clear()
        with pytest.raises(HTTPException):
            save_form(session, 10, 1, FormData({key: "oculto"}))
    finally:
        session.close()
        engine.dispose()

def test_navigation_metadata_is_not_a_setting():
    from starlette.datastructures import FormData

    from appgenesis.use_cases.message_values import validated_changes

    key = "custom_assinatura"
    field = dict(source_key=key, key=key, kind="text", label="Assinatura", value="old")
    # O controlador global 14_post_save_return.js junta estes parâmetros a cada POST.
    navigation = {"return_url": "/users/new?menu=sessoes&admin_tab=mensagens", "appgenesis_after_save": "1"}
    submitted = {key: "Equipa", **navigation}
    assert validated_changes([field], FormData(submitted), [], False) == {key: "Equipa"}
    for invalid in (navigation, {**submitted, "custom_injetado": "x"}, {**submitted, "return_target": "x"}):
        with pytest.raises(HTTPException) as exc:
            validated_changes([field], FormData(invalid), [], False)
        assert exc.value.status_code == 422


################################################################################
# (1) INTERRUPTORES DO FORMULÁRIO CONFIGURÁVEL DE MENSAGENS
################################################################################

def test_message_switches_preserve_values_and_token_protection():
    from pathlib import Path
    from jinja2 import Environment

    template = Path("templates/new_user.html").read_text(encoding="utf-8")
    start = template.index("{% for field in messages_fields %}")
    fragment = template[start:template.index('<div class="form-actions">', start)]
    render = Environment(autoescape=True).from_string(fragment).render
    fields = [
        dict(key="enabled", kind="flag", value=False),
        dict(key="scheduled_enabled", kind="flag", value=True),
        dict(key="custom_future", kind="flag", value=True, readonly=True),
        dict(key="access_token", kind="password"),
    ]
    html = render(messages_fields=fields, messages_settings={"token_configured": True})
    assert html.count('role="switch"') == html.count('type="checkbox"') == 4
    assert html.count('class="profile-flag-state-v1"') == 4
    for field in fields[:3]:
        control = html.split('name="' + field["key"] + '"', 1)[1].split(">", 1)[0]
        assert 'value="true"' in control
        assert ("checked" in control) == field["value"]
        assert ("disabled" in control) == field.get("readonly", False)
    assert 'name="clear_access_token" value="true" autocomplete="off">' in html
    assert "clear_access_token" not in render(messages_fields=fields, messages_settings={"token_configured": False})
    fields[-1]["readonly"] = True
    assert "clear_access_token" not in render(messages_fields=fields, messages_settings={"token_configured": True})
