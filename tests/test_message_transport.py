from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from appgenesis.services import message_transport as transport, whatsapp_settings as settings
from appgenesis.use_cases.message_values import persist_changes
from tests.test_whatsapp_settings import _session


################################################################################
# (1) ISOLAMENTO E SELEÇÃO DO ENVIO DA AGENDA
################################################################################

KEY = transport.TRANSPORT_FIELD


@pytest.fixture
def session():
    engine, db = _session()
    try:
        settings.save_whatsapp_settings(
            db, entity_id=10, enabled=True, department_name="Pastoreio",
            phone_number_id="1234567890", graph_api_version="v22.0",
            template_name="agenda_semanal", template_language="pt_PT",
            test_recipient_phone="+351912345678", intro_text="Aviso",
            access_token="fixture-secret", clear_access_token=False,
            scheduled_enabled=True, scheduled_recipient="+351912345679",
        )
        db.commit()
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.mark.parametrize("channel,ending", [("test", "78"), ("weekly", "79")])
@pytest.mark.parametrize("extras", [{}, {KEY: transport.CLOUD_API}])
def test_cloud_destination_and_ack(session, monkeypatch, channel, ending, extras):
    config = settings.whatsapp_credentials_for_entity(session, 10)
    config["additional_values"] = extras
    send = Mock(return_value=(True, "mid", None))
    monkeypatch.setattr(transport, "send_agenda_message", send)
    delivery = transport.prepare_delivery(10, channel, config)
    assert "fixture-secret" not in repr(delivery)
    assert delivery.send("Resumo")[0]
    assert send.call_args.args[:2] == (10, channel)
    assert send.call_args.args[2].endswith(ending)
    assert send.call_args.kwargs["access_token"] == "fixture-secret"
    send.assert_called_once()
    send.return_value = (True, "", None)
    assert not delivery.send("Resumo")[0]
    assert send.call_count == 2


@pytest.mark.parametrize("method", ["", None, "unknown", transport.WHATSAPP_WEB])
def test_no_fallback_or_activation(session, method):
    config = settings.whatsapp_credentials_for_entity(session, 10)
    config["additional_values"] = {KEY: method}
    for channel in ("test", "weekly"):
        assert transport.prepare_delivery(10, channel, config) is None
    with pytest.raises(HTTPException) as exc:
        persist_changes(session, 10, settings.public_whatsapp_settings(session, 10), {KEY: method})
    assert exc.value.status_code == 422


def test_change_persists_per_entity_without_reading_or_erasing_token(session, monkeypatch):
    def save(**changes):
        persist_changes(session, 10, settings.public_whatsapp_settings(session, 10), changes)
        session.commit()

    save(**{KEY: transport.WHATSAPP_WEB}, enabled=False, scheduled_enabled=False)
    assert KEY not in settings.public_whatsapp_settings(session, 11)["additional_values"]
    with monkeypatch.context() as patch:
        patch.setattr(settings, "_decrypt_access_token", lambda _: pytest.fail("unexpected decryption"))
        config = settings.whatsapp_credentials_for_entity(session, 10)
        assert config["additional_values"][KEY] == transport.WHATSAPP_WEB
        assert config["access_token"] == ""
    save(**{KEY: transport.CLOUD_API})
    config = settings.whatsapp_credentials_for_entity(session, 10)
    assert config["access_token"] == "fixture-secret"
    assert transport.prepare_delivery(10, "test", config) is None
    assert transport.prepare_delivery(10, "weekly", config) is None
