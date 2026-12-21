from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from appgenesis.routes import messages


def test_send_test_requires_edit_permission_on_active_entity(monkeypatch):
    context = SimpleNamespace(
        read_only=False,
        visible={"sessoes"},
        user_id=44,
        entity_id=1001,
    )
    monkeypatch.setattr(messages, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr(messages, "load_context", lambda *_args: context)
    monkeypatch.setattr(messages, "can_act_on_menu_v1", lambda *_args, **_kwargs: False)

    with pytest.raises(HTTPException) as caught:
        messages.send_messages_test(None)

    assert caught.value.status_code == 403


def test_send_test_reads_only_active_entity_configuration(monkeypatch):
    context = SimpleNamespace(
        read_only=False,
        visible={"sessoes"},
        user_id=44,
        entity_id=1001,
    )
    accessed_entities = []
    monkeypatch.setattr(messages, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr(messages, "load_context", lambda *_args: context)
    monkeypatch.setattr(messages, "can_act_on_menu_v1", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        messages,
        "whatsapp_credentials_for_entity",
        lambda _session, entity_id: accessed_entities.append(entity_id) or {"enabled": False},
    )

    response = messages.send_messages_test(None)

    assert accessed_entities == [1001]
    assert "mensagens_result=incomplete" in response.headers["location"]
