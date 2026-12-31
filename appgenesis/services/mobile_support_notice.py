"""Aviso do suporte no telemóvel (docs/specs/notificacoes-push-v1.md).

Regra (configurada no menu Serviços e suporte > Aplicativo):
- A entidade escreve (pedido novo ou mensagem): avisa os Owners com aparelho ligado.
- A Genesis responde: avisa as pessoas da entidade que têm uma das funções marcadas em "Quem recebe".
- "Avisar no telemóvel" desliga os dois sentidos.
Um aviso por evento (chave única), por isso nunca se repete. Erros ficam no log: não partem a gravação.
"""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.admin_subprocesses.registry import FUNCTIONS_ADMIN_CONFIG
from appgenesis.admin_subprocesses.repositories.functions_repository import FunctionsAdminRepository
from appgenesis.models import SidebarMenuSetting, User
from appgenesis.models.mobile_push import MobilePushDevice
from appgenesis.models.mobile_session import MobileSession
from appgenesis.models.support import SupportTicket
from appgenesis.services.access_filter import effective_functions_v1
from appgenesis.services.mobile_push import send_notices
from appgenesis.services.mobile_settings import SUPPORT_MENU_KEY, support_notice_options_v1
from appgenesis.services.user_system_type import user_system_type_v1

logger = logging.getLogger(__name__)
BODY_MAX_LENGTH = 140


def match_recipient_users(user_function_keys: dict[int, set[str]], recipient_keys: list[str]) -> list[int]:
    """Pessoas que têm pelo menos uma das funções escolhidas. Sem funções escolhidas, ninguém recebe."""
    wanted = set(recipient_keys)
    if not wanted:
        return []
    return sorted(user_id for user_id, keys in user_function_keys.items() if keys & wanted)


def _owner_user_ids(session: Session) -> list[int]:
    return list(session.scalars(select(User.id).where(User.system_type == "owner")).all())


def _entity_device_user_ids(session: Session, entity_id: int) -> list[int]:
    """Pessoas da entidade com sessão ativa e pelo menos um aparelho ligado."""
    rows = session.scalars(
        select(MobileSession.user_id)
        .join(MobilePushDevice, MobilePushDevice.session_id == MobileSession.id)
        .where(MobileSession.entity_id == entity_id, MobileSession.revoked_at.is_(None), MobilePushDevice.enabled.is_(True))
        .distinct()
    ).all()
    return sorted(set(rows))


def _entity_function_keys(session: Session, entity_id: int, user_ids: list[int]) -> dict[int, set[str]]:
    functions = FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(session, context={"entity_id": entity_id})
    result: dict[int, set[str]] = {}
    for user_id in user_ids:
        system_type = str(user_system_type_v1(session, user_id) or "").strip().lower()
        effective = effective_functions_v1(
            session, functions, entity_id=entity_id, user_id=user_id, user_system_type=system_type
        )
        result[user_id] = {str(row.get("key") or "") for row in effective if row.get("key")}
    return result


def notify_support_event(session: Session, *, ticket_id: int, from_owner: bool) -> int:
    """Avisa o lado que tem a resposta pendente. Devolve mensagens aceites pela Expo."""
    ticket = session.get(SupportTicket, int(ticket_id))
    if ticket is None:
        return 0
    menu_row = session.scalar(select(SidebarMenuSetting).where(
        SidebarMenuSetting.menu_key == SUPPORT_MENU_KEY, SidebarMenuSetting.entity_id == int(ticket.entity_id)))
    if menu_row is None:
        return 0
    try:
        menu_config = json.loads(menu_row.menu_config or "{}")
    except ValueError:
        return 0
    options = support_notice_options_v1(menu_config)
    if not options["enabled"]:
        return 0

    if from_owner:
        # A Genesis respondeu: avisa quem tem uma das funções escolhidas nesta entidade.
        candidates = _entity_device_user_ids(session, int(ticket.entity_id))
        recipients = match_recipient_users(_entity_function_keys(session, int(ticket.entity_id), candidates), options["recipients"])
    else:
        # A entidade escreveu: avisa os Owners com aparelho ligado.
        owners = set(_owner_user_ids(session))
        recipients = sorted(owners & set(_all_device_user_ids(session)))

    label = str(menu_row.label or "Suporte")
    body = f"{ticket.code}: {ticket.subject}"[:BODY_MAX_LENGTH]
    notices: list[dict[str, Any]] = [{
        "user_id": user_id,
        "entity_id": int(ticket.entity_id),
        "dedup_key": f"suporte:{uuid4().hex}",
        "title": label,
        "body": body,
        "data": {"menu": SUPPORT_MENU_KEY, "record": ""},
    } for user_id in recipients]
    return send_notices(session, notices) if notices else 0


def _all_device_user_ids(session: Session) -> list[int]:
    """Owners podem ter aparelho em qualquer entidade: todas as sessões com aparelho ligado."""
    return list(session.scalars(
        select(MobileSession.user_id)
        .join(MobilePushDevice, MobilePushDevice.session_id == MobileSession.id)
        .where(MobileSession.revoked_at.is_(None), MobilePushDevice.enabled.is_(True))
        .distinct()
    ).all())


def notify_support_event_seguro(session: Session, *, ticket_id: int, from_owner: bool) -> None:
    """Nunca deixa o aviso partir a resposta já gravada: erros ficam só no log."""
    try:
        notify_support_event(session, ticket_id=ticket_id, from_owner=from_owner)
    except Exception:  # noqa: BLE001 - o pedido já está gravado; o aviso é acessório
        logger.exception("push: falha ao avisar o suporte (pedido %s)", ticket_id)


__all__ = ["match_recipient_users", "notify_support_event", "notify_support_event_seguro"]
