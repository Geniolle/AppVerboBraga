from __future__ import annotations

import base64
import hmac
import os
import re
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from sqlalchemy import select, text

from appgenesis.config.settings import settings
from appgenesis.services.agenda_weekly_summary import DEFAULT_MEETING_TYPE, SUMMARY_DEFAULTS
from appgenesis.models import Department
from appgenesis.services.entity_menu_data import get_entity_menu_data, set_entity_menu_data


_MENU_KEY = "sessoes"
_DATA_KEY = "whatsapp_settings"
_SECRET_AAD = b"appgenesis:tenant-whatsapp-access-token:v1"
_LOCK_NAMESPACE = 1463898961


def _encryption_key() -> bytes:
    return hmac.digest(
        settings.APP_SECRET_KEY.encode("utf-8"),
        b"appgenesis:tenant-whatsapp-access-token:encryption-key:v1",
        "sha256",
    )


def _encrypt_access_token(token: str) -> str:
    nonce = os.urandom(12)
    encrypted = AESGCM(_encryption_key()).encrypt(nonce, token.encode("utf-8"), _SECRET_AAD)
    return "v1:" + base64.urlsafe_b64encode(nonce + encrypted).decode("ascii")


def _decrypt_access_token(envelope: str) -> str:
    if not envelope:
        return ""
    if not envelope.startswith("v1:"):
        raise ValueError("Formato de credencial não suportado.")
    raw = base64.urlsafe_b64decode(envelope[3:].encode("ascii"))
    if len(raw) < 29:
        raise ValueError("Credencial armazenada inválida.")
    return AESGCM(_encryption_key()).decrypt(raw[:12], raw[12:], _SECRET_AAD).decode("utf-8")


def _stored_settings(session: Any, entity_id: int) -> dict[str, Any]:
    stored = get_entity_menu_data(session, entity_id, _MENU_KEY, _DATA_KEY, {})
    return stored if isinstance(stored, dict) else {}


def public_whatsapp_settings(session: Any, entity_id: int) -> dict[str, Any]:
    stored = _stored_settings(session, entity_id)
    return {
        "enabled": bool(stored.get("enabled")),
        "scheduled_enabled": bool(stored.get("scheduled_enabled")),
        "scheduled_recipient": str(stored.get("scheduled_recipient") or ""),
        "weekday": int(stored.get("weekday", 6)),
        "send_time": stored.get("send_time", "09:00"),
        "timezone": stored.get("timezone", "Europe/Lisbon"),
        "preview_limit": int(stored.get("preview_limit", 3)),
        "meeting_type": stored.get("meeting_type", DEFAULT_MEETING_TYPE),
        **{key: stored.get(key, default) for key, default in SUMMARY_DEFAULTS.items()},
        "department_name": str(stored.get("department_name") or ""),
        "phone_number_id": str(stored.get("phone_number_id") or ""),
        "graph_api_version": str(stored.get("graph_api_version") or settings.WHATSAPP_GRAPH_API_VERSION),
        "template_name": str(stored.get("template_name") or ""),
        "template_language": str(stored.get("template_language") or "pt_PT"),
        "test_recipient_phone": str(stored.get("test_recipient_phone") or ""),
        "intro_text": str(stored.get("intro_text") or ""),
        "additional_values": dict(stored.get("additional_values") or {}),
        "token_configured": bool(stored.get("access_token_encrypted")),
    }


def whatsapp_credentials_for_entity(session: Any, entity_id: int) -> dict[str, Any]:
    stored = _stored_settings(session, entity_id)
    try:
        access_token = _decrypt_access_token(str(stored.get("access_token_encrypted") or ""))
    except Exception as exc:
        raise HTTPException(503, "A credencial WhatsApp não pode ser lida. Volte a configurá-la.") from exc
    return {**public_whatsapp_settings(session, entity_id), "access_token": access_token}


def claim_weekly_message_slot(session: Any, entity_id: int, week_key: str) -> bool:
    """Claim one entity/week before network I/O; an ambiguous send is never retried automatically."""
    if session.get_bind().dialect.name == "postgresql":
        session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :entity_id)"),
            {"namespace": _LOCK_NAMESPACE + 1, "entity_id": int(entity_id)},
        )
    state = get_entity_menu_data(session, entity_id, _MENU_KEY, "whatsapp_weekly_delivery", {})
    if isinstance(state, dict) and str(state.get("week_key") or "") == week_key:
        return False
    set_entity_menu_data(
        session,
        entity_id,
        _MENU_KEY,
        "whatsapp_weekly_delivery",
        {"week_key": week_key, "status": "sending"},
    )
    session.commit()
    return True


def finish_weekly_message_slot(session: Any, entity_id: int, week_key: str, *, accepted: bool) -> None:
    state = get_entity_menu_data(session, entity_id, _MENU_KEY, "whatsapp_weekly_delivery", {})
    if not isinstance(state, dict) or str(state.get("week_key") or "") != week_key:
        return
    state["status"] = "accepted" if accepted else "not_confirmed"
    set_entity_menu_data(session, entity_id, _MENU_KEY, "whatsapp_weekly_delivery", state)
    session.commit()


def lock_message_settings(session: Any, entity_id: int) -> None:
    if session.get_bind().dialect.name == "postgresql":
        session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :entity_id)"),
            {"namespace": _LOCK_NAMESPACE, "entity_id": int(entity_id)},
        )


def save_whatsapp_settings(
    session: Any,
    *,
    entity_id: int,
    enabled: bool,
    department_name: str,
    phone_number_id: str,
    graph_api_version: str,
    template_name: str,
    template_language: str,
    test_recipient_phone: str,
    intro_text: str,
    access_token: str,
    clear_access_token: bool,
    meeting_type: str | None = None,
    additional_values: dict[str, Any] | None = None,
    summary_texts: dict[str, str] | None = None,
    user_id: int | None = None,
    weekday: int = 6,
    send_time: str = "09:00",
    timezone: str = "Europe/Lisbon",
    preview_limit: int = 3,
    scheduled_enabled: bool = False,
    scheduled_recipient: str = "",
) -> dict[str, Any]:
    lock_message_settings(session, entity_id)
    department = str(department_name or "").strip()
    phone_id = str(phone_number_id or "").strip()
    version = str(graph_api_version or "").strip()
    clean_template_name = str(template_name or "").strip()
    clean_template_language = str(template_language or "").strip()
    recipient = str(test_recipient_phone or "").strip()
    intro = str(intro_text or "").strip()
    supplied_token = str(access_token or "").strip()

    if department and session.scalar(
        select(Department.id).where(
            Department.entity_id == entity_id,
            Department.name == department,
            Department.is_active.is_(True),
        ).limit(1)
    ) is None:
        raise HTTPException(422, "Selecione um departamento ativo da entidade.")
    if phone_id and not re.fullmatch(r"[0-9]{5,30}", phone_id):
        raise HTTPException(422, "O Phone Number ID deve conter apenas os dígitos fornecidos pela Meta.")
    if version and not re.fullmatch(r"v[0-9]+\.[0-9]+", version):
        raise HTTPException(422, "A versão da Graph API deve seguir o formato vNN.N.")
    if clean_template_name and not re.fullmatch(r"[a-z0-9_]{1,512}", clean_template_name):
        raise HTTPException(422, "O nome do modelo deve usar apenas letras minúsculas, números e underscore.")
    if clean_template_language and not re.fullmatch(r"[a-z]{2}_[A-Z]{2}", clean_template_language):
        raise HTTPException(422, "O idioma do modelo deve seguir o formato pt_PT.")
    if len(intro) > 500:
        raise HTTPException(422, "O texto introdutório pode ter até 500 caracteres.")

    stored = _stored_settings(session, entity_id)
    selected_type = (meeting_type if meeting_type is not None else stored.get("meeting_type", DEFAULT_MEETING_TYPE)).strip()
    if not selected_type or len(selected_type) > 160:
        raise HTTPException(422, "Indique o tipo de agendamento.")
    from appgenesis.services.message_variables import variable_names, resolve_variables

    proposed = {**stored, **(summary_texts or {}), "intro_text": intro}
    variables = variable_names(proposed)
    if variables:
        from appgenesis.menu_settings import get_sidebar_menu_settings

        menus = get_sidebar_menu_settings(session, active_entity_id=entity_id)
        proposed.update(
            additional_values={**(stored.get("additional_values") or {}), **(additional_values or {})},
            enabled=enabled, scheduled_enabled=scheduled_enabled, meeting_type=selected_type,
            department_name=department, weekday=weekday, preview_limit=preview_limit,
        )
        if resolve_variables(session, entity_id, menus, proposed, user_id=user_id) is None:
            raise HTTPException(422, "Verifique os campos de texto usados no resumo.")
    texts = {}
    for key, default in SUMMARY_DEFAULTS.items():
        value = (summary_texts or {}).get(key, stored.get(key, default)).strip()
        allowed = {"quantidade", "departamento"}
        if key == "item_text":
            allowed = {"numero", "titulo", "assuntos", "data", "hora", "local"}
        elif key.startswith("missing_"):
            allowed = set()
        if not key.startswith("missing_"):
            allowed.update(variables)
        remaining = re.sub(r"\{(\w+)\}", lambda m: "" if m[1] in allowed else m[0], value)
        if not value or len(value) > 500 or "{" in remaining or "}" in remaining:
            raise HTTPException(422, "Verifique os textos e as variáveis do resumo.")
        texts[key] = value
    encrypted_token = str(stored.get("access_token_encrypted") or "")
    if clear_access_token:
        encrypted_token = ""
    elif supplied_token:
        encrypted_token = _encrypt_access_token(supplied_token)

    clean_recipient = ""
    if recipient:
        from appgenesis.services.whatsapp import normalize_whatsapp_recipient

        clean_recipient = normalize_whatsapp_recipient(recipient)
        if not clean_recipient:
            raise HTTPException(422, "Indique um número de teste válido com código do país.")

    if enabled and not (
        department and phone_id and version and clean_template_name and clean_template_language
        and encrypted_token and clean_recipient
    ):
        raise HTTPException(422, "Para ativar, preencha departamento, Phone Number ID, modelo aprovado, idioma, token e número de teste.")

    try:
        ZoneInfo(timezone)
        if time.fromisoformat(send_time).strftime("%H:%M") != send_time:
            raise ValueError
        if weekday not in range(7) or not 1 <= preview_limit <= 20:
            raise ValueError
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise HTTPException(422, "Verifique dia, hora, fuso e quantidade de reuniões.") from exc
    from appgenesis.services.whatsapp import normalize_whatsapp_recipient
    destination = normalize_whatsapp_recipient(scheduled_recipient) if scheduled_recipient else ""
    if scheduled_recipient and not destination:
        raise HTTPException(422, "Destino semanal inválido.")
    if scheduled_enabled and not (department and phone_id and version and clean_template_name
                                  and clean_template_language and encrypted_token and destination):
        raise HTTPException(422, "Complete a configuração e o destino semanal para ativar.")
    updated = {
        **stored,
        "additional_values": {**(stored.get("additional_values") or {}), **(additional_values or {})},
        "weekday": weekday, "send_time": send_time, "timezone": timezone,
        "preview_limit": preview_limit, "scheduled_enabled": scheduled_enabled,
        "scheduled_recipient": destination, "meeting_type": selected_type, **texts,
        "enabled": bool(enabled),
        "department_name": department,
        "phone_number_id": phone_id,
        "graph_api_version": version or settings.WHATSAPP_GRAPH_API_VERSION,
        "template_name": clean_template_name,
        "template_language": clean_template_language or "pt_PT",
        "test_recipient_phone": clean_recipient,
        "intro_text": intro,
        "access_token_encrypted": encrypted_token,
    }
    set_entity_menu_data(session, entity_id, _MENU_KEY, _DATA_KEY, updated)
    return public_whatsapp_settings(session, entity_id)


__all__ = [
    "claim_weekly_message_slot",
    "finish_weekly_message_slot",
    "public_whatsapp_settings",
    "save_whatsapp_settings",
    "whatsapp_credentials_for_entity",
]
