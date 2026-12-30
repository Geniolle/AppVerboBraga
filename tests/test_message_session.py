from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from jinja2 import Environment
from starlette.datastructures import FormData

from appgenesis.services.agenda_summary_fields import add_fields
from appgenesis.services.message_form import message_fields
from appgenesis.services.message_transport import TRANSPORT_FIELD, SESSION_FIELD
from appgenesis.use_cases import message_session as service
from appgenesis.use_cases.message_values import validated_changes


################################################################################
# (1) CONFIGURAÇÃO E AUTORIZAÇÃO DA ENTIDADE
################################################################################

def fields_for_session():
    config = dict(local_process_fields=True, additional_fields=[
        dict(key="custom_mensagens", field_type="header", label="Mensagens"),
    ], process_visible_field_rows=[dict(field_key="custom_wa_intro_text", header_key="custom_mensagens")])
    assert add_fields(config, web_session=True) == 2
    assert add_fields(config, web_session=True) == 0
    config["additional_fields"][-1]["manual_list_items"][0] = "start | Ligar agora"
    menu = dict(key="sessoes", process_additional_fields=config["additional_fields"],
                process_visible_field_rows=config["process_visible_field_rows"])
    return message_fields([menu], 10, {"additional_values": {}}, [])


def test_editable_fields_and_render():
    fields = fields_for_session()
    assert [f["key"] for f in fields] == [TRANSPORT_FIELD, SESSION_FIELD]
    assert fields[0]["value"] == "cloud_api"
    data = {TRANSPORT_FIELD: "whatsapp_web"}
    assert validated_changes(fields, FormData(data), [], False) == data
    with pytest.raises(HTTPException):
        validated_changes(fields, FormData({SESSION_FIELD: "start"}), [], False)
    template = Path("templates/new_user.html").read_text(encoding="utf-8")
    start = template.index("{% for field in messages_fields %}")
    fragment = template[start:template.index('<div class="form-actions">', start)]
    html = Environment(autoescape=True).from_string(fragment).render(messages_fields=fields,
                                                                     current_entity_number=123, current_user_entity_number=999)
    assert 'data-entity="123"' in html and "Ligar agora" in html
    assert 'value="cloud_api" selected' in html and 'data-private-action="send"' not in html


def test_permissions_and_method():
    fields = fields_for_session()
    settings = {"additional_values": {TRANSPORT_FIELD: "whatsapp_web"}}
    service.authorize(fields, [], "qr", settings)
    for action in ("send", "receipt", "anything"):
        with pytest.raises(HTTPException):
            service.authorize(fields, [], action, settings)
    with pytest.raises(HTTPException):
        service.authorize(fields, [], "qr", {"additional_values": {}})
    fields[-1]["readonly"] = True
    with pytest.raises(HTTPException):
        service.authorize(fields, [], "qr", settings)


def test_private_endpoint(monkeypatch):
    monkeypatch.delenv("WA_PAIRING_ENTITIES", raising=False)
    with pytest.raises(HTTPException) as exc:
        service.session_result(123, "start")
    assert exc.value.status_code == 409
    def transport(uds, retries):
        assert uds == "/run/wa/123/api.sock" and retries == 0

        def handle(request):
            assert request.url.path in ("/v1/123/qr", "/v1/123/status")
            return httpx.Response(200, json={"state": "starting", "qr": "private-fixture"})
        return httpx.MockTransport(handle)
    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    assert service.session_result(123, "status") == {"state": "starting"}
    result = service.session_result(123, "qr")
    assert result["image"].startswith("data:image/png;base64,") and "qr" not in result


def test_entity_change_refused_and_no_cache(monkeypatch):
    from appgenesis.routes import messages
    from contextlib import nullcontext
    monkeypatch.setattr(messages, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr(messages, "_require_messages_admin", lambda *_: object())
    monkeypatch.setattr(service, "authorized_number", lambda *_: 123)
    monkeypatch.setattr(service, "session_result", lambda *_: {"state": "idle"})
    request = SimpleNamespace(headers={"X-Entity-Number": "124"})
    with pytest.raises(HTTPException) as exc:
        messages.manage_session(request, "qr")
    assert exc.value.status_code == 409
    request.headers["X-Entity-Number"] = "123"
    assert "no-store" in messages.manage_session(request, "status").headers["cache-control"]
