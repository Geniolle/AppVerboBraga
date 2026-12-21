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
