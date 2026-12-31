"""Emparelhamento autorizado apenas para o número da entidade ativa."""
import os

import httpx
import segno
from fastapi import HTTPException

from appgenesis.models.entity import Entity
from appgenesis.services.message_transport import ACTIONS, SESSION_FIELD, TRANSPORT_FIELD, WHATSAPP_WEB, transport_key
from appgenesis.services.profile import get_hidden_process_targets_from_rules, get_readonly_process_targets_from_rules
from appgenesis.services.whatsapp_settings import public_whatsapp_settings


################################################################################
# (1) AÇÕES CONFIGURADAS NA FICHA E AUTORIZAÇÃO
################################################################################

STATES = ("idle", "starting", "ready", "closing", "failed")


def authorize(fields, rules, action, settings, *, individual=False):
    values = {f["source_key"]: f["value"] for f in fields}
    blocked = get_hidden_process_targets_from_rules(rules, values) | get_readonly_process_targets_from_rules(
        rules, values, values
    )
    editable = {f["source_key"]: f for f in fields if not f["readonly"] and f["source_key"] not in blocked}
    if individual and not {"custom_wa_enabled", "custom_wa_test_recipient_phone"} <= editable.keys():
        raise HTTPException(403, "Teste individual indisponível.")
    controls = editable.get(SESSION_FIELD, {}).get("controls", {})
    if ("custom_mensagens" in blocked or TRANSPORT_FIELD not in editable
            or action not in ACTIONS or action not in controls):
        raise HTTPException(403, "Ação indisponível.")
    if action != "stop" and (transport_key(settings["additional_values"]) != WHATSAPP_WEB or
                             WHATSAPP_WEB not in {o["value"] for o in editable[TRANSPORT_FIELD]["options"]}):
        raise HTTPException(409, "Verifique o método de envio gravado.")


def active_number(session, context):
    entity = session.get(Entity, context.entity_id)
    if not entity or not entity.is_active or not entity.entity_number:
        raise HTTPException(403, "Entidade indisponível.")
    return entity.entity_number


def authorized_number(session, context, action, *, individual=False):
    from appgenesis.menu_settings import get_sidebar_menu_settings
    from appgenesis.services.message_form import message_fields
    from appgenesis.services.page import _active_department_options_v1

    number = active_number(session, context)
    settings = public_whatsapp_settings(session, context.entity_id)
    menus = get_sidebar_menu_settings(session, active_entity_id=context.entity_id)
    fields = message_fields(menus, context.entity_id, settings, _active_department_options_v1(session, context.entity_id),
                            session=session, user_id=context.user_id)
    menu = next((m for m in menus if m.get("key") == "sessoes"), {})
    authorize(fields, menu.get("process_subsequent_fields", []), action, settings, individual=individual)
    return number


################################################################################
# (2) SOCKET PRIVADO E QR EFÉMERO
################################################################################

def session_result(number, action):
    if type(number) is not int or number <= 0 or action not in ACTIONS:
        raise HTTPException(403, "Ação indisponível.")
    if action == "start" and str(number) not in os.getenv("WA_PAIRING_ENTITIES", "").split(","):
        raise HTTPException(409, "Emparelhamento desativado.")
    try:
        transport = httpx.HTTPTransport(uds=f"/run/wa/{number}/api.sock", retries=0)
        with httpx.Client(transport=transport, timeout=8, trust_env=False) as client:
            response = client.post(f"http://localhost/v1/{number}/{action}", json={})
            response.raise_for_status()
            body = response.json()
        if not isinstance(body, dict) or body.get("state") not in STATES:
            raise ValueError
        result = {"state": body["state"]}
        if action == "qr" and body["state"] == "starting" and body.get("qr"):
            qr = body["qr"]
            if not isinstance(qr, str) or len(qr.encode()) > 1200:
                raise ValueError
            result["image"] = segno.make_qr(qr, error="m").png_data_uri(scale=4)
        return result
    except (httpx.HTTPError, OSError, ValueError):
        raise HTTPException(503, "Sessão indisponível.") from None
