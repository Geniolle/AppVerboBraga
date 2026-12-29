import json

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from appgenesis.domains.webhooks import agenda_delivery as delivery, use_cases
from appgenesis.models.entity_menu_data import EntityMenuData


################################################################################
# (1) ENVIO ISOLADO E NOTIFICAÇÕES DA META
################################################################################

@pytest.fixture
def sessions(monkeypatch):
    engine = create_engine("sqlite://")
    EntityMenuData.__table__.create(engine)
    factory = sessionmaker(engine)
    monkeypatch.setattr(delivery, "SessionLocal", factory)
    monkeypatch.setattr(use_cases, "find_member_by_whatsapp_message_id", lambda *args: None)
    yield factory
    engine.dispose()


def send():
    return delivery.send_agenda_message(
        10, "test", "+351912345678", "Conteúdo reservado", phone_number_id="123456",
        access_token="secret-test", graph_api_version="v25.0", template_name="teste", template_language="pt_PT",
    )


def state(sessions):
    with sessions() as session:
        row = session.scalars(select(EntityMenuData)).one()
        assert row.entity_id == 10
        assert all(x not in row.data for x in ("912345678", "Conteúdo", "secret-test", "wamid.", "privado"))
        return json.loads(row.data)


def notify(sessions, status, ref="", mid="wamid.one", sender="123456"):
    item = dict(id=mid, status=status, biz_opaque_callback_data=ref, errors=[dict(code=131026, title="privado")])
    value = dict(statuses=[item], metadata=dict(phone_number_id=sender))
    with sessions() as session:
        return use_cases.record_whatsapp_delivery_statuses(session, {"entry": [{"changes": [{"value": value}]}]})


def test_accepted_does_not_mean_delivered(sessions, monkeypatch):
    def post(url, **kwargs):
        assert kwargs["json"]["biz_opaque_callback_data"].startswith("wa-agenda-")
        return httpx.Response(200, json={"messages": [{"id": "wamid.one"}]})

    monkeypatch.setattr(httpx, "post", post)
    assert send()[0]
    assert state(sessions)["status"] == "accepted"
    assert notify(sessions, "failed", sender="999999") == 0
    assert notify(sessions, "failed", mid="wamid.other") == 0
    assert notify(sessions, "failed") == 1
    assert state(sessions)["error_code"] == 131026
    assert notify(sessions, "sent") == 1
    assert state(sessions)["status"] == "failed"


def test_callback_before_http_response_and_duplicates(sessions, monkeypatch):
    def post(url, **kwargs):
        ref = kwargs["json"]["biz_opaque_callback_data"]
        assert notify(sessions, "delivered", ref) == 1
        assert notify(sessions, "read", ref, mid="wamid.other") == 0
        return httpx.Response(200, json={"messages": [{"id": "wamid.one"}]})

    monkeypatch.setattr(httpx, "post", post)
    assert send()[0]
    assert state(sessions)["status"] == "delivered"
    for status in ("read", "read", "failed", "sent"):
        assert notify(sessions, status) == 1
    assert state(sessions)["status"] == "read"
    assert state(sessions)["error_code"] is None


def test_rejection_retains_only_code(sessions, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(
        400, json={"error": {"code": 10, "message": "privado"}}))
    assert send() == (False, "", "Meta #10")
    assert state(sessions)["error_code"] == 10


def test_ambiguous_network_failure_not_retried(sessions, monkeypatch):
    calls = []

    def post(*args, **kwargs):
        calls.append(True)
        raise httpx.ReadTimeout("privado")

    monkeypatch.setattr(httpx, "post", post)
    assert not send()[0]
    assert calls == [True]
    assert state(sessions)["status"] == "unconfirmed"
