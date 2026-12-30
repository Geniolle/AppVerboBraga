"""Push das pendências (desenho Q4): 'Para resolver' e 'Aguardando confirmação'.

Corre depois de cada gravação de processo. Usa a mesma lista do Início do app, para cada pessoa
da entidade com sessão ativa e aparelho ligado. Um aviso por pendência e pessoa (`dedup_key`).
Quando a pendência deixa de existir, o envio é apagado para voltar a avisar se reabrir.

Limite v1: só as linhas com registo abrível (as da subsecção 'Aguardando confirmação' de `equipa`
não trazem registo e ficam sem push).
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from appgenesis.models import EntityUser
from appgenesis.models.mobile_push import MobilePushDevice, MobilePushSend
from appgenesis.models.mobile_session import MobileSession
from appgenesis.services import mobile_home
from appgenesis.services.mobile_push import send_notices
from appgenesis.services.mobile_sessions import MobileActor

logger = logging.getLogger(__name__)

PREFIX = "pendencia:"
TAG_CONFIRMAR = "Por confirmar"


def _recipients(session: Session, entity_id: int) -> list[MobileActor]:
    """Pessoas da entidade com sessão ativa e pelo menos um aparelho ligado."""
    rows = session.execute(
        select(MobileSession.id, MobileSession.user_id, MobileSession.entity_user_id, EntityUser.login_email)
        .join(EntityUser, (EntityUser.entity_id == MobileSession.entity_id) & (EntityUser.id == MobileSession.entity_user_id))
        .where(MobileSession.entity_id == entity_id)
        .where(MobileSession.user_id.in_(select(MobilePushDevice.user_id).where(MobilePushDevice.enabled.is_(True))))
    ).all()
    seen: set[int] = set()
    actors: list[MobileActor] = []
    for session_id, user_id, entity_user_id, login_email in rows:
        if user_id in seen:
            continue
        seen.add(user_id)
        actors.append(MobileActor(
            session_id=session_id, user_id=user_id, login_email=login_email, full_name="",
            entity_id=entity_id, entity_name="", entity_logo_url="", entity_user_id=entity_user_id,
        ))
    return actors


def _pendencias_do_inicio(session: Session, actor: MobileActor) -> list[dict[str, Any]]:
    """Linhas abríveis de 'Para resolver' e 'Aguardando confirmação' no Início desta pessoa."""
    notices: list[dict[str, Any]] = []
    for card in mobile_home.list_home_cards(session, actor):
        is_pendencia = str(card.get("key", "")).startswith("pendencias-")
        is_confirmar = (card.get("tag") or {}).get("label") == TAG_CONFIRMAR
        if not (is_pendencia or is_confirmar):
            continue
        for group in card.get("groups", []):
            for row in group.get("rows", []):
                target = row.get("open")
                if not target or not target.get("record"):
                    continue
                notices.append({
                    "menu": target["menu"], "record": target["record"],
                    "title": card.get("title") or "AppGenesis",
                    "text": row.get("text") or "",
                })
    return notices


def notify_pendencias(session: Session, entity_id: int) -> int:
    """Avisa quem ganhou pendência nova; apaga o envio de quem a perdeu. Devolve mensagens aceites."""
    notices: list[dict[str, Any]] = []
    keep: dict[int, set[str]] = {}
    for actor in _recipients(session, entity_id):
        for item in _pendencias_do_inicio(session, actor):
            key = f"{PREFIX}{item['menu']}:{item['record']}:{item['title']}"
            keep.setdefault(actor.user_id, set()).add(key)
            notices.append({
                "user_id": actor.user_id,
                "entity_id": entity_id,
                "dedup_key": key,
                "title": "AppGenesis",
                "body": f"{item['title']}: {item['text']}" if item["text"] else item["title"],
                "data": {"menu": item["menu"], "record": item["record"]},
            })
    # Pendência resolvida: apaga o envio para voltar a avisar se reabrir.
    for user_id in {actor.user_id for actor in _recipients(session, entity_id)}:
        session.execute(delete(MobilePushSend).where(
            MobilePushSend.user_id == user_id,
            MobilePushSend.dedup_key.startswith(PREFIX),
            MobilePushSend.dedup_key.notin_(keep.get(user_id, set())),
        ))
    session.commit()
    return send_notices(session, notices) if notices else 0


def notify_pendencias_seguro(session: Session, entity_id: int) -> None:
    """Nunca deixa o push partir a gravação: erros ficam só no log."""
    try:
        notify_pendencias(session, entity_id)
    except Exception:  # noqa: BLE001 - o registo já está gravado; o push é acessório
        session.rollback()
        logger.exception("push: falha ao avisar pendências da entidade %s", entity_id)


__all__ = ["notify_pendencias", "notify_pendencias_seguro"]
