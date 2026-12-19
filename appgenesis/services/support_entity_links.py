"""Ligacoes de acesso ao suporte Genesis (aba Ligacoes de Servicos e suporte).

Regras:
- So o legado cria/encerra a propria ligacao (quem chama valida o perfil de administrador).
- Prazo de 1 a SUPPORT_LINK_MAX_DAYS dias; uma ligacao ativa por entidade.
- Vencida ou encerrada, o acesso do Owner acaba. A expiracao e avaliada a cada leitura.
- Owner ve todas as entidades; legado ve so as proprias ligacoes.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import Entity
from appgenesis.models.support_link import (
    SUPPORT_LINK_CLOSE_EXPIRED,
    SUPPORT_LINK_CLOSE_MANUAL,
    SUPPORT_LINK_DEFAULT_DAYS,
    SUPPORT_LINK_MAX_DAYS,
    SupportEntityLink,
    SupportEntityLinkEvent,
)

LINK_STATE_ACTIVE = "ativa"
LINK_STATE_EXPIRED = "expirada"
LINK_STATE_CLOSED = "encerrada"
LINK_STATE_NONE = "sem ligacao"
LINK_STATE_LABELS = {
    LINK_STATE_ACTIVE: "Ativa",
    LINK_STATE_EXPIRED: "Expirada",
    LINK_STATE_CLOSED: "Encerrada",
    LINK_STATE_NONE: "Sem ligação",
}


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _state_of(row: SupportEntityLink, now: datetime) -> str:
    if row.closed_at is not None:
        return LINK_STATE_CLOSED if row.close_reason == SUPPORT_LINK_CLOSE_MANUAL else LINK_STATE_EXPIRED
    if _as_utc(row.expires_at) <= now:
        return LINK_STATE_EXPIRED
    return LINK_STATE_ACTIVE


def _add_event(
    session: Session,
    row: SupportEntityLink,
    *,
    actor_user_id: Optional[int],
    actor_name: str,
    action: str,
    detail: str = "",
) -> None:
    session.add(
        SupportEntityLinkEvent(
            link_id=int(row.id),
            entity_id=int(row.entity_id),
            actor_user_id=actor_user_id,
            actor_name=actor_name[:255],
            action=action,
            detail=detail,
        )
    )


def close_expired_entity_links(session: Session, *, now: Optional[datetime] = None) -> None:
    """Fecha ligacoes vencidas (acao do sistema, registrada na auditoria)."""
    moment = now or _now()
    rows = session.execute(
        select(SupportEntityLink).where(
            SupportEntityLink.closed_at.is_(None),
            SupportEntityLink.expires_at <= moment,
        ).with_for_update(skip_locked=True)
    ).scalars().all()
    for row in rows:
        row.closed_at = moment
        row.close_reason = SUPPORT_LINK_CLOSE_EXPIRED
        _add_event(
            session,
            row,
            actor_user_id=None,
            actor_name="Sistema",
            action="expirada",
            detail="Prazo vencido",
        )
    if rows:
        session.flush()


def validate_link_days(days: Any) -> int:
    try:
        value = int(days)
    except (TypeError, ValueError):
        raise ValueError("Informe o número de dias.")
    if value < 1 or value > SUPPORT_LINK_MAX_DAYS:
        raise ValueError(f"O prazo deve ser de 1 a {SUPPORT_LINK_MAX_DAYS} dias.")
    return value


def get_active_entity_link(session: Session, *, entity_id: int, now: Optional[datetime] = None) -> Optional[SupportEntityLink]:
    moment = now or _now()
    close_expired_entity_links(session, now=moment)
    return session.execute(
        select(SupportEntityLink)
        .where(
            SupportEntityLink.entity_id == int(entity_id),
            SupportEntityLink.closed_at.is_(None),
            SupportEntityLink.expires_at > moment,
        )
        .order_by(SupportEntityLink.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def active_link_entity_ids(session: Session, *, now: Optional[datetime] = None) -> set[int]:
    """Entidades com ligacao ativa agora. Usado para liberar o acesso do Owner."""
    moment = now or _now()
    close_expired_entity_links(session, now=moment)
    rows = session.execute(
        select(SupportEntityLink.entity_id).where(
            SupportEntityLink.closed_at.is_(None),
            SupportEntityLink.expires_at > moment,
        )
    ).scalars().all()
    return {int(entity_id) for entity_id in rows}


def create_entity_link(
    session: Session,
    *,
    entity_id: int,
    days: Any,
    actor_user_id: Optional[int],
    actor_name: str,
    now: Optional[datetime] = None,
) -> SupportEntityLink:
    moment = now or _now()
    value = validate_link_days(days)
    if get_active_entity_link(session, entity_id=entity_id, now=moment) is not None:
        raise ValueError("Já existe uma ligação ativa para esta entidade.")
    row = SupportEntityLink(
        entity_id=int(entity_id),
        granted_by_user_id=actor_user_id,
        granted_by_name=actor_name[:255],
        days=value,
        expires_at=moment + timedelta(days=value),
    )
    session.add(row)
    session.flush()
    _add_event(
        session,
        row,
        actor_user_id=actor_user_id,
        actor_name=actor_name,
        action="criada",
        detail=f"Acesso liberado por {value} dia(s)",
    )
    session.flush()
    return row


def close_entity_link(
    session: Session,
    *,
    entity_id: int,
    link_id: int,
    actor_user_id: Optional[int],
    actor_name: str,
    now: Optional[datetime] = None,
) -> SupportEntityLink:
    moment = now or _now()
    row = session.get(SupportEntityLink, int(link_id))
    if row is None or int(row.entity_id) != int(entity_id):
        raise ValueError("Ligação não encontrada.")
    if _state_of(row, moment) != LINK_STATE_ACTIVE:
        raise ValueError("Esta ligação já não está ativa.")
    row.closed_at = moment
    row.close_reason = SUPPORT_LINK_CLOSE_MANUAL
    _add_event(
        session,
        row,
        actor_user_id=actor_user_id,
        actor_name=actor_name,
        action="encerrada",
        detail="Encerrada pelo legado",
    )
    session.flush()
    return row


def record_owner_open(
    session: Session,
    *,
    link: SupportEntityLink,
    actor_user_id: Optional[int],
    actor_name: str,
    support_login: str = "",
) -> None:
    detail = "Owner abriu a entidade"
    if support_login:
        detail += f" via conta de suporte {support_login}"
    _add_event(
        session,
        link,
        actor_user_id=actor_user_id,
        actor_name=actor_name,
        action="aberta_pelo_owner",
        detail=detail,
    )
    session.flush()


def _link_to_dict(row: SupportEntityLink, now: datetime) -> dict[str, Any]:
    state = _state_of(row, now)
    return {
        "id": int(row.id),
        "days": int(row.days),
        "state": state,
        "state_label": LINK_STATE_LABELS[state],
        "granted_by_name": row.granted_by_name or "",
        "created_at": _as_utc(row.created_at).strftime("%d/%m/%Y %H:%M") if row.created_at else "",
        "expires_at": _as_utc(row.expires_at).strftime("%d/%m/%Y %H:%M"),
        "closed_at": _as_utc(row.closed_at).strftime("%d/%m/%Y %H:%M") if row.closed_at else "",
    }


def list_entity_links(session: Session, *, entity_id: int, now: Optional[datetime] = None) -> list[dict[str, Any]]:
    moment = now or _now()
    close_expired_entity_links(session, now=moment)
    rows = session.execute(
        select(SupportEntityLink)
        .where(SupportEntityLink.entity_id == int(entity_id))
        .order_by(SupportEntityLink.id.desc())
    ).scalars().all()
    return [_link_to_dict(row, moment) for row in rows]


def list_owner_entity_links(session: Session, *, now: Optional[datetime] = None) -> list[dict[str, Any]]:
    """Owner: todas as entidades com o estado da ligacao mais recente (ou sem ligacao)."""
    moment = now or _now()
    close_expired_entity_links(session, now=moment)
    entities = session.execute(select(Entity).order_by(Entity.name.asc(), Entity.id.asc())).scalars().all()
    latest_rows = session.execute(
        select(SupportEntityLink).order_by(SupportEntityLink.id.desc())
    ).scalars().all()
    latest_by_entity: dict[int, SupportEntityLink] = {}
    for row in latest_rows:
        latest_by_entity.setdefault(int(row.entity_id), row)

    result: list[dict[str, Any]] = []
    for entity in entities:
        latest = latest_by_entity.get(int(entity.id))
        item: dict[str, Any] = {
            "entity_id": int(entity.id),
            "entity_name": entity.name or "",
            "entity_number": entity.entity_number,
            "is_active": bool(entity.is_active),
            "link": None,
            "can_open": False,
        }
        if latest is not None:
            link_dict = _link_to_dict(latest, moment)
            item["link"] = link_dict
            item["can_open"] = link_dict["state"] == LINK_STATE_ACTIVE and bool(entity.is_active)
            item["link_id"] = int(latest.id)
        result.append(item)
    return result


def build_entity_links_context(
    session: Session,
    *,
    entity_id: Optional[int],
    is_owner: bool,
    can_manage_links: bool,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Dados da aba Ligacoes para o template.

    Owner (fora da ligacao): lista todas as entidades e pode abrir as ativas.
    Legado (ou Owner dentro de entidade ligada): ve so as proprias ligacoes;
    can_manage_links = administrador da entidade (pode liberar e encerrar).
    """
    moment = now or _now()
    context: dict[str, Any] = {
        "links_is_owner": bool(is_owner),
        "links_owner_entities": [],
        "links_entity_items": [],
        "links_active": None,
        "links_can_manage": bool(can_manage_links),
        "links_max_days": SUPPORT_LINK_MAX_DAYS,
        "links_default_days": SUPPORT_LINK_DEFAULT_DAYS,
    }
    if is_owner:
        context["links_owner_entities"] = list_owner_entity_links(session, now=moment)
    if entity_id is not None:
        items = list_entity_links(session, entity_id=int(entity_id), now=moment)
        context["links_entity_items"] = items
        active = get_active_entity_link(session, entity_id=int(entity_id), now=moment)
        context["links_active"] = _link_to_dict(active, moment) if active is not None else None
    return context


def get_active_entity_link_by_id(session: Session, *, link_id: int, now: Optional[datetime] = None) -> Optional[SupportEntityLink]:
    moment = now or _now()
    close_expired_entity_links(session, now=moment)
    row = session.get(SupportEntityLink, int(link_id))
    if row is None or _state_of(row, moment) != LINK_STATE_ACTIVE:
        return None
    return row
