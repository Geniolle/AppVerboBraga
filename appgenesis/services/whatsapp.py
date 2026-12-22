from __future__ import annotations

import re
from typing import Any

import httpx

from appgenesis.config.settings import settings

def has_whatsapp_verification_config() -> bool:
    return bool(
        settings.WHATSAPP_ACCESS_TOKEN
        and settings.WHATSAPP_PHONE_NUMBER_ID
        and settings.WHATSAPP_TEMPLATE_NAME
        and settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN
    )

def normalize_whatsapp_recipient(raw_phone: str) -> str:
    clean_phone = (raw_phone or "").strip()
    if not clean_phone:
        return ""

    if clean_phone.startswith("00"):
        clean_phone = "+" + clean_phone[2:]

    digits_only = re.sub(r"\D", "", clean_phone)
    if clean_phone.startswith("+"):
        if len(digits_only) < 8 or len(digits_only) > 15:
            return ""
        return digits_only

    if clean_phone.startswith("351") and len(digits_only) >= 11:
        return digits_only

    if len(digits_only) == 9:
        return f"351{digits_only}"

    if 8 <= len(digits_only) <= 15:
        return digits_only
    return ""

def extract_whatsapp_api_error(payload: Any) -> str:
    if isinstance(payload, dict):
        error_block = payload.get("error")
        if isinstance(error_block, dict):
            message = str(error_block.get("message") or "").strip()
            details = str(
                error_block.get("error_user_msg")
                or error_block.get("error_data", {}).get("details")
                or ""
            ).strip()
            if message and details:
                return f"{message}: {details}"
            if message:
                return message
            if details:
                return details
    return "Falha na chamada da API do WhatsApp."

def send_whatsapp_verification_template(recipient_phone: str) -> tuple[bool, str, str]:
    if not has_whatsapp_verification_config():
        return (
            False,
            "",
            "Configuração WhatsApp incompleta. Defina token, número, template e verify token.",
        )
    return send_whatsapp_template(
        recipient_phone,
        settings.WHATSAPP_TEMPLATE_NAME,
        settings.WHATSAPP_TEMPLATE_LANGUAGE,
        [],
    )

def send_whatsapp_template(
    recipient_phone: str, template_name: str, language: str, body_params: list[str]
) -> tuple[bool, str, str]:
    if not (settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID):
        return False, "", "Configuração WhatsApp incompleta. Defina token e número."

    url = (
        f"https://graph.facebook.com/{settings.WHATSAPP_GRAPH_API_VERSION}"
        f"/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    template: dict[str, Any] = {
        "name": template_name,
        "language": {"code": language},
    }
    if body_params:
        template["components"] = [
            {"type": "body", "parameters": [{"type": "text", "text": p} for p in body_params]}
        ]
    payload = {
        "messaging_product": "whatsapp",
        "to": recipient_phone,
        "type": "template",
        "template": template,
    }

    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=20.0)
    except httpx.RequestError as exc:
        return False, "", f"Erro de rede ao contactar WhatsApp: {exc!s}"

    response_payload: Any
    try:
        response_payload = response.json()
    except ValueError:
        response_payload = {}

    if not response.is_success:
        return False, "", extract_whatsapp_api_error(response_payload)

    message_id = ""
    if isinstance(response_payload, dict):
        messages = response_payload.get("messages")
        if isinstance(messages, list) and messages:
            first_message = messages[0]
            if isinstance(first_message, dict):
                message_id = str(first_message.get("id") or "").strip()

    if not message_id:
        return False, "", "API do WhatsApp não devolveu id de mensagem."
    return True, message_id, ""


def send_whatsapp_text_message(
    recipient_phone: str,
    message: str,
    *,
    access_token: str | None = None,
    phone_number_id: str | None = None,
    graph_api_version: str | None = None,
) -> tuple[bool, str, str]:
    """Send free-form text to an individual recipient during an open 24-hour window."""
    clean_recipient = normalize_whatsapp_recipient(recipient_phone)
    clean_message = str(message or "").strip()
    if not clean_recipient or not clean_message:
        return False, "", "Destinatário ou mensagem inválidos."
    token = str(access_token if access_token is not None else settings.WHATSAPP_ACCESS_TOKEN).strip()
    number_id = str(phone_number_id if phone_number_id is not None else settings.WHATSAPP_PHONE_NUMBER_ID).strip()
    api_version = str(graph_api_version if graph_api_version is not None else settings.WHATSAPP_GRAPH_API_VERSION).strip()
    if not token or not number_id:
        return False, "", "Configuração WhatsApp incompleta. Defina token e número empresarial."

    url = f"https://graph.facebook.com/{api_version}/{number_id}/messages"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": clean_recipient,
        "type": "text",
        "text": {"preview_url": False, "body": clean_message},
    }

    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=20.0)
    except httpx.RequestError as exc:
        return False, "", f"Erro de rede ao contactar WhatsApp: {exc!s}"

    try:
        response_payload: Any = response.json()
    except ValueError:
        response_payload = {}
    if not response.is_success:
        return False, "", extract_whatsapp_api_error(response_payload)

    messages = response_payload.get("messages") if isinstance(response_payload, dict) else None
    message_id = str(messages[0].get("id") or "").strip() if isinstance(messages, list) and messages and isinstance(messages[0], dict) else ""
    if not message_id:
        return False, "", "API do WhatsApp não devolveu id de mensagem."
    return True, message_id, ""


def send_whatsapp_template_message(
    recipient_phone: str,
    body_text: str,
    *,
    access_token: str,
    phone_number_id: str,
    graph_api_version: str,
    template_name: str,
    template_language: str,
) -> tuple[bool, str, str]:
    """Send the complete Agenda summary as the first body parameter of an approved template."""
    clean_recipient = normalize_whatsapp_recipient(recipient_phone)
    clean_body = str(body_text or "").strip()
    if not clean_recipient or not clean_body or not template_name or not template_language:
        return False, "", "Destinatário, conteúdo ou modelo de mensagem inválidos."
    if len(clean_body) > 1024:
        return False, "", "O resumo excede 1024 caracteres, o limite do corpo do modelo de mensagem."
    token = str(access_token or "").strip()
    number_id = str(phone_number_id or "").strip()
    api_version = str(graph_api_version or "").strip()
    if not token or not number_id or not api_version:
        return False, "", "Configuração da API de mensagens incompleta."
    url = f"https://graph.facebook.com/{api_version}/{number_id}/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {
        "messaging_product": "whatsapp",
        "to": clean_recipient,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": template_language},
            "components": [{
                "type": "body",
                "parameters": [{"type": "text", "text": clean_body}],
            }],
        },
    }
    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=20.0)
    except httpx.RequestError as exc:
        return False, "", f"Erro de rede ao contactar a API de mensagens: {exc!s}"
    try:
        response_payload: Any = response.json()
    except ValueError:
        response_payload = {}
    if not response.is_success:
        return False, "", extract_whatsapp_api_error(response_payload)
    messages = response_payload.get("messages") if isinstance(response_payload, dict) else None
    message_id = (
        str(messages[0].get("id") or "").strip()
        if isinstance(messages, list) and messages and isinstance(messages[0], dict)
        else ""
    )
    if not message_id:
        return False, "", "API de mensagens não devolveu id de mensagem."
    return True, message_id, ""

def map_whatsapp_delivery_status(status_value: str) -> str:
    normalized = (status_value or "").strip().lower()
    if normalized in {"read", "delivered"}:
        return "active"
    if normalized in {"failed", "undelivered"}:
        return "invalid"
    if normalized in {"sent"}:
        return "pending"
    return "pending"

__all__ = [
    "has_whatsapp_verification_config",
    "normalize_whatsapp_recipient",
    "extract_whatsapp_api_error",
    "send_whatsapp_verification_template",
    "send_whatsapp_template",
    "send_whatsapp_text_message",
    "send_whatsapp_template_message",
    "map_whatsapp_delivery_status",
]
