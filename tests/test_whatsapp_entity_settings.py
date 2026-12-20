from __future__ import annotations

from types import SimpleNamespace

import pytest

import appgenesis.services.whatsapp_entity_settings as whatsapp_settings
from appgenesis.services.whatsapp_entity_settings import (
    WhatsAppSettingsError,
    get_whatsapp_settings_for_delivery_v1,
    get_whatsapp_settings_public_v1,
    save_whatsapp_settings_v1,
)


class _Session:
    def __init__(self):
        self.row = None

    def scalar(self, _query):
        return self.row

    def add(self, row):
        self.row = row

    def flush(self):
        return None


def _set_test_key(monkeypatch, key):
    monkeypatch.setattr(whatsapp_settings, "settings", SimpleNamespace(APP_SECRET_KEY=key))


def test_whatsapp_token_encrypted_and_scoped_by_entity(monkeypatch):
    _set_test_key(monkeypatch, "unit-test-key-" + "x" * 48)
    cipher = whatsapp_settings._encrypt_token(10, "synthetic-token-for-test")
    assert "synthetic-token-for-test" not in cipher
    assert whatsapp_settings._decrypt_token(10, cipher) == "synthetic-token-for-test"
    with pytest.raises(WhatsAppSettingsError):
        whatsapp_settings._decrypt_token(11, cipher)


def test_save_keeps_token_private_and_public_view_never_returns_it(monkeypatch):
    _set_test_key(monkeypatch, "unit-test-key-" + "y" * 48)
    session = _Session()
    save_whatsapp_settings_v1(
        session,
        entity_id=1001,
        graph_api_version="v23.0",
        phone_number_id="123456789",
        access_token="synthetic-test-secret",
        test_recipient_phone="+351900000000",
        template_name="weekly_summary",
        template_language="pt_PT",
        is_enabled=True,
    )
    public = get_whatsapp_settings_public_v1(session, 1001)
    assert public["token_configured"] is True
    assert "access_token" not in public
    assert "synthetic-test-secret" not in session.row.access_token_ciphertext
    delivered = get_whatsapp_settings_for_delivery_v1(session, entity_id=1001)
    assert delivered["access_token"] == "synthetic-test-secret"
    assert delivered["phone_number_id"] == "123456789"


def test_activation_rejects_missing_required_settings():
    with pytest.raises(WhatsAppSettingsError):
        save_whatsapp_settings_v1(
            _Session(),
            entity_id=1001,
            graph_api_version="",
            phone_number_id="",
            access_token="",
            test_recipient_phone="",
            template_name="",
            template_language="",
            is_enabled=True,
        )
