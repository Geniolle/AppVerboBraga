from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings
from appgenesis.models.whatsapp_entity_settings import WhatsAppEntitySettings


class WhatsAppSettingsError(ValueError):
    pass


def _cipher() -> AESGCM:
    secret = str(settings.APP_SECRET_KEY or "").encode("utf-8")
    if len(secret) < 32:
        raise WhatsAppSettingsError("A chave de segurança da aplicação não permite proteger as credenciais.")
    key = hmac.new(secret, b"appgenesis:whatsapp-entity-settings:v1", hashlib.sha256).digest()
    return AESGCM(key)


def _encrypt_token(entity_id: int, token: str) -> str:
    nonce = os.urandom(12)
    ciphertext = _cipher().encrypt(nonce, token.encode("utf-8"), f"entity:{entity_id}".encode("ascii"))
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def _decrypt_token(entity_id: int, ciphertext: str) -> str:
    try:
        packed = base64.urlsafe_b64decode(ciphertext.encode("ascii"))
        return _cipher().decrypt(packed[:12], packed[12:], f"entity:{entity_id}".encode("ascii")).decode("utf-8")
    except Exception as exc:
        raise WhatsAppSettingsError("Não foi possível ler a credencial WhatsApp protegida.") from exc


def get_whatsapp_settings_public_v1(session: Session, entity_id: int) -> dict[str, Any]:
    row = session.scalar(select(WhatsAppEntitySettings).where(WhatsAppEntitySettings.entity_id == entity_id))
    if row is None:
        return {
            "graph_api_version": "",
            "phone_number_id": "",
            "test_recipient_phone": "",
            "template_name": "",
            "template_language": "",
            "is_enabled": False,
            "token_configured": False,
        }
    return {
        "graph_api_version": row.graph_api_version,
        "phone_number_id": row.phone_number_id,
        "test_recipient_phone": row.test_recipient_phone,
        "template_name": row.template_name,
        "template_language": row.template_language,
        "is_enabled": bool(row.is_enabled),
        "token_configured": bool(row.access_token_ciphertext),
    }


def save_whatsapp_settings_v1(
    session: Session,
    *,
    entity_id: int,
    graph_api_version: str,
    phone_number_id: str,
    access_token: str,
    test_recipient_phone: str,
    template_name: str,
    template_language: str,
    is_enabled: bool,
) -> None:
    version = graph_api_version.strip()
    number_id = phone_number_id.strip()
    recipient = test_recipient_phone.strip()
    template = template_name.strip()
    language = template_language.strip()
    clean_token = access_token.strip()
    row = session.scalar(select(WhatsAppEntitySettings).where(WhatsAppEntitySettings.entity_id == entity_id))
    if is_enabled:
        if not (version and number_id and (clean_token or (row and row.access_token_ciphertext)) and recipient and template and language):
            raise WhatsAppSettingsError("Para ativar, preencha versão da API, Phone Number ID, token, número de teste e modelo e idioma aprovados.")
    if len(version) > 20 or len(number_id) > 100 or len(recipient) > 30 or len(template) > 120 or len(language) > 20:
        raise WhatsAppSettingsError("Um dos campos excede o tamanho permitido.")
    if version and not re.fullmatch(r"v[0-9]+\.[0-9]+", version):
        raise WhatsAppSettingsError("A versão da Graph API deve seguir o formato vNN.N.")
    if number_id and not number_id.isdigit():
        raise WhatsAppSettingsError("O Phone Number ID deve conter apenas algarismos.")
    if template and not re.fullmatch(r"[A-Za-z0-9_]+", template):
        raise WhatsAppSettingsError("O nome do modelo contém caracteres não permitidos.")
    if language and not re.fullmatch(r"[a-z]{2}_[A-Z]{2}", language):
        raise WhatsAppSettingsError("O idioma do modelo deve seguir o formato pt_PT.")
    if row is None:
        row = WhatsAppEntitySettings(entity_id=entity_id)
        session.add(row)
    row.graph_api_version = version
    row.phone_number_id = number_id
    row.test_recipient_phone = recipient
    row.template_name = template
    row.template_language = language
    row.is_enabled = bool(is_enabled)
    if clean_token:
        row.access_token_ciphertext = _encrypt_token(entity_id, clean_token)
    session.flush()


def get_whatsapp_settings_for_delivery_v1(session: Session, *, entity_id: int) -> dict[str, Any] | None:
    row = session.scalar(select(WhatsAppEntitySettings).where(WhatsAppEntitySettings.entity_id == entity_id))
    if row is None or not row.is_enabled:
        return None
    if not row.access_token_ciphertext:
        raise WhatsAppSettingsError("A integração WhatsApp está ativa sem credencial configurada.")
    return {
        "graph_api_version": row.graph_api_version,
        "phone_number_id": row.phone_number_id,
        "access_token": _decrypt_token(entity_id, row.access_token_ciphertext),
        "test_recipient_phone": row.test_recipient_phone,
        "template_name": row.template_name,
        "template_language": row.template_language,
    }
