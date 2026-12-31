import json

import httpx
import pytest
from fastapi import HTTPException

from appgenesis.services.message_transport import TRANSPORT_FIELD, WHATSAPP_WEB, prepare_delivery
from appgenesis.services import whatsapp_settings
from appgenesis.use_cases.message_session import authorize
from tests.test_message_session import fields_for_session
from tests.test_whatsapp_settings import _session


################################################################################
# (1) PILOTO ISOLADO POR ENTIDADE, SEM CREDENCIAIS CLOUD
################################################################################

def config():
    return dict(additional_values={TRANSPORT_FIELD: WHATSAPP_WEB}, department_name="Equipa",
                test_recipient_phone="351900000000", enabled=True)


def test_save_web_without_cloud():
    engine, session = _session()
    try:
        values = config()
        values.update(department_name="Pastoreio", phone_number_id="", graph_api_version="", template_name="",
                      template_language="", intro_text="", access_token="", clear_access_token=False)
        whatsapp_settings.save_whatsapp_settings(session, entity_id=10, **values)
        session.commit()
        saved = whatsapp_settings.whatsapp_credentials_for_entity(session, 10)
        assert not saved["access_token"] and saved["enabled"]
        assert saved["additional_values"][TRANSPORT_FIELD] == WHATSAPP_WEB
        with pytest.raises(HTTPException):
            whatsapp_settings.save_whatsapp_settings(session, entity_id=10, scheduled_enabled=True, **values)
    finally:
        session.close()
        engine.dispose()


def test_number_permissions_and_gate(monkeypatch):
    fields = fields_for_session()
    with pytest.raises(HTTPException):
        authorize(fields, [], "status", config(), individual=True)
    for name in ("enabled", "test_recipient_phone"):
        fields.append(dict(source_key="custom_wa_" + name, value=True, readonly=False))
    authorize(fields, [], "status", config(), individual=True)
    fields[-1]["readonly"] = True
    with pytest.raises(HTTPException):
        authorize(fields, [], "status", config(), individual=True)
    monkeypatch.setenv("WA_WEB_TEST_ENTITY", "123")
    monkeypatch.delenv("WA_WEB_TEST_ID", raising=False)
    assert prepare_delivery(1, "test", config(), entity_number=123) is None
    monkeypatch.setenv("WA_WEB_TEST_ID", "a" * 32)
    assert prepare_delivery(1, "test", config(), entity_number=124) is None
    assert prepare_delivery(1, "weekly", config(), entity_number=123) is None
    assert prepare_delivery(1, "test", dict(config(), test_recipient_phone="123@g.us"), entity_number=123) is None


@pytest.mark.parametrize("outcome,accepted", [("sent", True), ("delivered", True), ("submitted", False),
                                              ("failed", False), ("unknown", False), ("timeout", False)])
def test_send_once(monkeypatch, outcome, accepted):
    monkeypatch.setenv("WA_WEB_TEST_ENTITY", "123")
    monkeypatch.setenv("WA_WEB_TEST_ID", "a" * 32)
    sent = []

    def transport(uds, retries):
        assert uds == "/run/wa/123/api.sock" and retries == 0

        def handle(request):
            assert request.url.path.startswith("/v1/123/")
            if request.url.path.endswith("/receipt"):
                return httpx.Response(200, json={"status": "unknown" if sent else "missing"})
            if request.url.path.endswith("/status"):
                return httpx.Response(200, json={"state": "ready"})
            assert request.url.path.endswith("/send")
            sent.append(json.loads(request.content))
            if outcome == "timeout":
                raise httpx.ReadTimeout("timeout")
            return httpx.Response(200, json={"status": outcome})
        return httpx.MockTransport(handle)

    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    delivery = prepare_delivery(1, "test", config(), entity_number=123)
    assert "351900000000" not in repr(delivery)
    assert not delivery.send("")[0] and not delivery.send("x" * 4097)[0]
    assert delivery.send("Resumo")[0] is accepted
    assert delivery.send("Resumo")[2] == "reserved"
    assert sent == [{"recipient": "351900000000", "message": "Resumo", "id": "a" * 32}]


def test_stale_panel_cannot_switch_to_cloud_or_another_entity(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from appgenesis.routes import messages
    from appgenesis.use_cases import message_session

    context = SimpleNamespace(entity_id=9)
    monkeypatch.setattr(messages, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr(messages, "_require_messages_admin", lambda *_: context)
    monkeypatch.setattr(messages, "whatsapp_credentials_for_entity", lambda *_: {"enabled": True})
    monkeypatch.setattr(message_session, "active_number", lambda *_: 123)
    for method, number in (("whatsapp_web", "123"), ("cloud_api", "124")):
        req = SimpleNamespace(query_params={"method": method, "entity_number": number})
        with pytest.raises(HTTPException) as exc:
            messages.send_messages_test(req)
        assert exc.value.status_code == 409
