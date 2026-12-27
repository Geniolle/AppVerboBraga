from appgenesis.services import whatsapp


class _Response:
    is_success = True

    @staticmethod
    def json():
        return {"messages": [{"id": "wamid.test-message"}]}


def test_sends_free_form_text_to_normalized_individual_recipient(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        whatsapp,
        "settings",
        SimpleNamespace(
            WHATSAPP_ACCESS_TOKEN="test-token",
            WHATSAPP_PHONE_NUMBER_ID="test-phone-id",
            WHATSAPP_GRAPH_API_VERSION="v22.0",
        ),
    )
    captured = {}

    def fake_post(url, *, headers, json, timeout):
        captured.update(url=url, headers=headers, payload=json, timeout=timeout)
        return _Response()

    monkeypatch.setattr(whatsapp.httpx, "post", fake_post)

    result = whatsapp.send_whatsapp_text_message("912 345 678", "Resumo das reuniões")

    assert result == (True, "wamid.test-message", "")
    assert captured["payload"]["to"] == "351912345678"
    assert captured["payload"]["type"] == "text"
    assert captured["payload"]["text"]["body"] == "Resumo das reuniões"


def test_invalid_recipient_does_not_call_whatsapp(monkeypatch):
    called = False

    def fake_post(*args, **kwargs):
        nonlocal called
        called = True
        return _Response()

    monkeypatch.setattr(whatsapp.httpx, "post", fake_post)

    result = whatsapp.send_whatsapp_text_message("invalid", "Resumo")

    assert result[0] is False
    assert called is False


def test_sends_summary_as_approved_template_body_parameter(monkeypatch):
    captured = {}

    def fake_post(url, *, headers, json, timeout):
        captured.update(url=url, headers=headers, payload=json, timeout=timeout)
        return _Response()

    monkeypatch.setattr(whatsapp.httpx, "post", fake_post)
    result = whatsapp.send_whatsapp_template_message(
        "+351912345678",
        "Próximas reuniões: 2\n\n   1. Planeamento\tgeral\r\n2. Revisão",
        access_token="tenant-token",
        phone_number_id="123456789",
        graph_api_version="v22.0",
        template_name="agenda_semanal",
        template_language="pt_PT",
    )

    assert result == (True, "wamid.test-message", "")
    assert captured["payload"]["type"] == "template"
    assert captured["payload"]["template"]["name"] == "agenda_semanal"
    assert captured["payload"]["template"]["language"] == {"code": "pt_PT"}
    assert captured["payload"]["template"]["components"][0]["parameters"][0]["text"] == "Próximas reuniões: 2 | 1. Planeamento geral | 2. Revisão"


def test_template_summary_above_body_limit_is_blocked_before_api_call(monkeypatch):
    called = False

    def fake_post(*args, **kwargs):
        nonlocal called
        called = True
        return _Response()

    monkeypatch.setattr(whatsapp.httpx, "post", fake_post)
    result = whatsapp.send_whatsapp_template_message(
        "+351912345678",
        "x" * 1025,
        access_token="tenant-token",
        phone_number_id="123456789",
        graph_api_version="v22.0",
        template_name="agenda_semanal",
        template_language="pt_PT",
    )

    assert result[0] is False
    assert "1024" in result[2]
    assert called is False
