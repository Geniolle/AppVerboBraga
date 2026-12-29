"""Notificações push do app móvel (Expo Push). Regras: docs/specs/notificacoes-push-v1.md.

- Cada aparelho regista o seu token (`ExponentPushToken[...]`) com a sessão do app.
- O interruptor do Menu liga/desliga só esse aparelho.
- Uma notificação por pendência e por pessoa (`MobilePushSend`); volta a enviar só depois de a pendência ser resolvida.
"""

from __future__ import annotations

import logging
import re
from time import time
from typing import Any, Iterable

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from appgenesis.models.mobile_push import MobilePushDevice, MobilePushSend
from appgenesis.services.mobile_sessions import MobileActor

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
EXPO_BATCH_SIZE = 100
TOKEN_MAX_LENGTH = 200
_TOKEN_PATTERN = re.compile(r"^Expo(nent)?PushToken\[[A-Za-z0-9_\-]{1,160}\]$")


# ###################################################################################
# (1) TOKENS E INTERRUPTOR
# ###################################################################################
def is_valid_expo_token(token: str) -> bool:
    clean = str(token or "").strip()
    return len(clean) <= TOKEN_MAX_LENGTH and bool(_TOKEN_PATTERN.match(clean))


def register_device_token(session: Session, actor: MobileActor, token: str) -> bool:
    """Grava ou atualiza o token deste aparelho e liga o interruptor. False se o formato não for de Expo."""
    clean = str(token or "").strip()
    if not is_valid_expo_token(clean):
        return False
    now = int(time())
    row = session.scalar(select(MobilePushDevice).where(MobilePushDevice.session_id == actor.session_id))
    if row is None:
        # Um token pode ter ficado de outra sessão: passa a pertencer a esta.
        session.execute(delete(MobilePushDevice).where(MobilePushDevice.expo_token == clean))
        session.add(MobilePushDevice(
            session_id=actor.session_id, user_id=actor.user_id, expo_token=clean,
            enabled=True, created_at=now, updated_at=now,
        ))
    else:
        row.expo_token = clean
        row.user_id = actor.user_id
        row.enabled = True
        row.updated_at = now
    session.commit()
    return True


def device_push_status(session: Session, actor: MobileActor) -> dict[str, bool]:
    """Estado do interruptor deste aparelho: se tem token registado e se está ligado."""
    row = session.scalar(select(MobilePushDevice).where(MobilePushDevice.session_id == actor.session_id))
    if row is None:
        return {"has_token": False, "enabled": False}
    return {"has_token": True, "enabled": bool(row.enabled)}


def set_device_enabled(session: Session, actor: MobileActor, enabled: bool) -> bool:
    """Interruptor do Menu: só afeta o aparelho desta sessão."""
    row = session.scalar(select(MobilePushDevice).where(MobilePushDevice.session_id == actor.session_id))
    if row is None:
        return False
    row.enabled = bool(enabled)
    row.updated_at = int(time())
    session.commit()
    return True


# ###################################################################################
# (2) ENVIO
# ###################################################################################
def build_messages(tokens_and_notice: Iterable[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Corpo do pedido à API Expo: uma mensagem por token. `data` leva menu e registo para abrir o ecrã certo."""
    return [
        {
            "to": token,
            "title": notice["title"],
            "body": notice["body"],
            "sound": "default",
            "data": notice.get("data", {}),
        }
        for token, notice in tokens_and_notice
    ]


def send_notices(session: Session, notices: list[dict[str, Any]]) -> int:
    """Envia cada aviso a todos os aparelhos ligados da pessoa. Devolve o número de mensagens aceites pela Expo.

    Cada aviso tem: user_id, dedup_key, title, body, data. Um aviso já enviado para a mesma pessoa é ignorado.
    """
    pairs: list[tuple[MobilePushDevice, dict[str, Any]]] = []
    for notice in notices:
        already = session.scalar(select(MobilePushSend.id).where(
            MobilePushSend.user_id == notice["user_id"], MobilePushSend.dedup_key == notice["dedup_key"]))
        if already is not None:
            continue
        devices = session.scalars(select(MobilePushDevice).where(
            MobilePushDevice.user_id == notice["user_id"], MobilePushDevice.enabled.is_(True))).all()
        if not devices:
            continue
        session.add(MobilePushSend(
            user_id=notice["user_id"], entity_id=notice["entity_id"],
            dedup_key=notice["dedup_key"], sent_at=int(time()),
        ))
        pairs.extend((device, notice) for device in devices)
    session.commit()
    if not pairs:
        return 0
    return _post_to_expo(session, pairs)


def _post_to_expo(session: Session, pairs: list[tuple[MobilePushDevice, dict[str, Any]]]) -> int:
    accepted = 0
    with httpx.Client(timeout=10) as client:
        for start in range(0, len(pairs), EXPO_BATCH_SIZE):
            batch = pairs[start:start + EXPO_BATCH_SIZE]
            messages = build_messages((device.expo_token, notice) for device, notice in batch)
            try:
                response = client.post(EXPO_PUSH_URL, json=messages, headers={"Accept": "application/json"})
                response.raise_for_status()
                tickets = response.json().get("data", [])
            except (httpx.HTTPError, ValueError):
                logger.warning("push: envio para a Expo falhou (%s mensagens)", len(messages))
                continue
            for (device, _notice), ticket in zip(batch, tickets):
                if ticket.get("status") == "ok":
                    accepted += 1
                elif (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                    device.enabled = False
                    device.updated_at = int(time())
    session.commit()
    return accepted


def clear_notice(session: Session, user_id: int, dedup_key: str) -> None:
    """Pendência resolvida: apaga o registo de envio para poder voltar a notificar se reabrir."""
    session.execute(delete(MobilePushSend).where(
        MobilePushSend.user_id == user_id, MobilePushSend.dedup_key == dedup_key))
    session.commit()


__all__ = [
    "build_messages",
    "clear_notice",
    "is_valid_expo_token",
    "register_device_token",
    "send_notices",
    "set_device_enabled",
]
