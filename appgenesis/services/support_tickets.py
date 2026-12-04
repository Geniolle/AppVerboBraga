"""Suporte: solicitacoes da entidade e conversa com o Owner.

Escopo: entidade legada ve so as proprias solicitacoes (entity_id). O Owner ve todas e
responde em qualquer uma. Nao lidas: a entidade ve a resposta do Owner; o Owner ve a mensagem da entidade.
"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models.support import (
    SUPPORT_STATUS_LABELS,
    SUPPORT_STATUSES,
    SupportEvent,
    SupportMessage,
    SupportTicket,
)

SUPPORT_CATEGORIES = ("Erro no sistema", "Dúvida de uso", "Acesso/login", "Sugestão", "Outro")
SUBJECT_MAX_LENGTH = 200
BODY_MAX_LENGTH = 5000


def _clean_text(raw: Any, max_length: int, field_label: str, *, feminine: bool = False) -> str:
    clean = str(raw or "").strip()
    if not clean:
        raise ValueError(f"{field_label} obrigat{'ória' if feminine else 'ório'}")
    if len(clean) > max_length:
        raise ValueError(f"{field_label} com mais de {max_length} caracteres")
    return clean


def _ticket_to_dict(row: SupportTicket, entity_name: str = "", entity_number: Any = None) -> dict[str, Any]:
    return {
        "id": int(row.id),
        "entity_id": int(row.entity_id),
        "entity_name": entity_name,
        "entity_number": entity_number,
        "subject": row.subject,
        "category": row.category,
        "related_menu_key": row.related_menu_key or "",
        "status": row.status,
        "status_label": SUPPORT_STATUS_LABELS.get(row.status, row.status),
        "created_by_name": row.created_by_name or "",
        "created_by_email": row.created_by_email or "",
        "owner_unread": bool(row.owner_unread),
        "entity_unread": bool(row.entity_unread),
        "last_message_at": row.last_message_at.isoformat() if row.last_message_at else "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def _event_to_dict(row: SupportEvent) -> dict[str, Any]:
    return {
        "action": row.action,
        "detail": row.detail or "",
        "actor_name": row.actor_name or "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def _message_to_dict(row: SupportMessage) -> dict[str, Any]:
    return {
        "id": int(row.id),
        "author_name": row.author_name or "",
        "author_is_owner": bool(row.author_is_owner),
        "body": row.body,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def create_support_ticket(
    session: Session,
    *,
    entity_id: int,
    user_id: Optional[int],
    user_name: str,
    user_email: str,
    subject: Any,
    category: Any,
    body: Any,
    related_menu_key: Any = "",
) -> int:
    clean_subject = _clean_text(subject, SUBJECT_MAX_LENGTH, "Assunto")
    clean_body = _clean_text(body, BODY_MAX_LENGTH, "Descrição", feminine=True)
    clean_category = str(category or "").strip()
    if clean_category not in SUPPORT_CATEGORIES:
        raise ValueError("Categoria inválida")
    row = SupportTicket(
        entity_id=int(entity_id),
        subject=clean_subject,
        category=clean_category,
        related_menu_key=str(related_menu_key or "").strip().lower()[:80],
        status="aberto",
        created_by_user_id=user_id,
        created_by_name=str(user_name or "")[:255],
        created_by_email=str(user_email or "")[:255],
        owner_unread=True,
        entity_unread=False,
    )
    session.add(row)
    session.flush()
    session.add(
        SupportMessage(
            entity_id=int(entity_id),
            ticket_id=int(row.id),
            author_user_id=user_id,
            author_name=str(user_name or "")[:255],
            author_is_owner=False,
            body=clean_body,
        )
    )
    _add_event(session, row, actor_user_id=user_id, actor_name=user_name, action="aberto", detail="Pedido aberto")
    session.flush()
    return int(row.id)


def _add_event(
    session: Session,
    ticket: SupportTicket,
    *,
    actor_user_id: Optional[int],
    actor_name: Any,
    action: str,
    detail: str,
) -> None:
    session.add(
        SupportEvent(
            entity_id=int(ticket.entity_id),
            ticket_id=int(ticket.id),
            actor_user_id=actor_user_id,
            actor_name=str(actor_name or "")[:255],
            action=action,
            detail=detail,
        )
    )


def list_events(session: Session, *, ticket: SupportTicket) -> list[dict[str, Any]]:
    rows = session.execute(
        select(SupportEvent)
        .where(SupportEvent.entity_id == ticket.entity_id, SupportEvent.ticket_id == ticket.id)
        .order_by(SupportEvent.created_at.asc(), SupportEvent.id.asc())
    ).scalars().all()
    return [_event_to_dict(row) for row in rows]


def get_support_ticket(session: Session, *, ticket_id: Any, entity_id: Optional[int]) -> Optional[SupportTicket]:
    """entity_id=None: Owner (todas as entidades). Senao so a propria entidade."""
    try:
        clean_id = int(ticket_id)
    except (TypeError, ValueError):
        return None
    statement = select(SupportTicket).where(SupportTicket.id == clean_id)
    if entity_id is not None:
        statement = statement.where(SupportTicket.entity_id == int(entity_id))
    return session.execute(statement).scalars().first()


def list_support_tickets(session: Session, *, entity_id: Optional[int], entity_names: dict[int, tuple[str, Any]] | None = None) -> list[dict[str, Any]]:
    statement = select(SupportTicket).order_by(SupportTicket.last_message_at.desc(), SupportTicket.id.desc())
    if entity_id is not None:
        statement = statement.where(SupportTicket.entity_id == int(entity_id))
    names = entity_names or {}
    rows = session.execute(statement).scalars().all()
    result = []
    for row in rows:
        name, number = names.get(int(row.entity_id), ("", None))
        result.append(_ticket_to_dict(row, name, number))
    return result


def list_messages(session: Session, *, ticket: SupportTicket) -> list[dict[str, Any]]:
    rows = session.execute(
        select(SupportMessage)
        .where(SupportMessage.entity_id == ticket.entity_id, SupportMessage.ticket_id == ticket.id)
        .order_by(SupportMessage.created_at.asc(), SupportMessage.id.asc())
    ).scalars().all()
    return [_message_to_dict(row) for row in rows]


def add_support_message(
    session: Session,
    *,
    ticket: SupportTicket,
    user_id: Optional[int],
    user_name: str,
    is_owner: bool,
    body: Any,
) -> None:
    clean_body = _clean_text(body, BODY_MAX_LENGTH, "Mensagem", feminine=True)
    session.add(
        SupportMessage(
            entity_id=int(ticket.entity_id),
            ticket_id=int(ticket.id),
            author_user_id=user_id,
            author_name=str(user_name or "")[:255],
            author_is_owner=bool(is_owner),
            body=clean_body,
        )
    )
    if is_owner:
        ticket.entity_unread = True
    else:
        ticket.owner_unread = True
        if ticket.status in ("resolvido", "fechado"):
            ticket.status = "aberto"
    ticket.last_message_at = func.now()
    session.flush()


def mark_support_ticket_read(ticket: SupportTicket, *, is_owner: bool) -> None:
    if is_owner:
        ticket.owner_unread = False
    else:
        ticket.entity_unread = False


def set_support_ticket_status(ticket: SupportTicket, status: Any) -> None:
    clean_status = str(status or "").strip().lower()
    if clean_status not in SUPPORT_STATUSES:
        raise ValueError("Estado inválido")
    ticket.status = clean_status


def change_support_ticket_status(
    session: Session,
    *,
    ticket: SupportTicket,
    status: Any,
    actor_user_id: Optional[int],
    actor_name: Any,
) -> None:
    old_status = ticket.status
    set_support_ticket_status(ticket, status)
    if ticket.status != old_status:
        _add_event(
            session,
            ticket,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            action="estado",
            detail=f"Estado alterado de {SUPPORT_STATUS_LABELS.get(old_status, old_status)} para {SUPPORT_STATUS_LABELS[ticket.status]}",
        )
    session.flush()


def count_owner_unread(session: Session) -> int:
    return int(
        session.scalar(select(func.count()).select_from(SupportTicket).where(SupportTicket.owner_unread.is_(True))) or 0
    )


def count_entity_unread(session: Session, entity_id: int) -> int:
    return int(
        session.scalar(
            select(func.count()).select_from(SupportTicket).where(
                SupportTicket.entity_id == int(entity_id), SupportTicket.entity_unread.is_(True)
            )
        )
        or 0
    )


__all__ = [
    "SUPPORT_CATEGORIES",
    "add_support_message",
    "count_entity_unread",
    "count_owner_unread",
    "create_support_ticket",
    "get_support_ticket",
    "change_support_ticket_status",
    "list_events",
    "list_messages",
    "list_support_tickets",
    "mark_support_ticket_read",
    "set_support_ticket_status",
]


def build_support_context(
    session: Session,
    *,
    entity_id: Optional[int],
    is_owner: bool,
    selected_ticket_id: Any = "",
) -> dict[str, Any]:
    """Dados da aba Suporte para o template. Owner ve todas as entidades; legado so a propria."""
    from appgenesis.models import Entity

    scope_entity_id = None if is_owner else (int(entity_id) if entity_id is not None else -1)
    entity_names: dict[int, tuple[str, Any]] = {}
    if is_owner:
        for row in session.execute(select(Entity.id, Entity.name, Entity.entity_number)).all():
            entity_names[int(row.id)] = (str(row.name or ""), row.entity_number)
    tickets = (
        list_support_tickets(session, entity_id=scope_entity_id, entity_names=entity_names)
        if scope_entity_id != -1
        else []
    )

    selected_ticket = None
    selected_messages: list[dict[str, Any]] = []
    selected_events: list[dict[str, Any]] = []
    clean_selected = str(selected_ticket_id or "").strip()
    if clean_selected.isdigit() and scope_entity_id != -1:
        row = get_support_ticket(session, ticket_id=clean_selected, entity_id=scope_entity_id)
        if row is not None:
            mark_support_ticket_read(row, is_owner=is_owner)
            session.commit()
            name, number = entity_names.get(int(row.entity_id), ("", None))
            selected_ticket = _ticket_to_dict(row, name, number)
            selected_messages = list_messages(session, ticket=row)
            selected_events = list_events(session, ticket=row)

    return {
        "support_is_owner": bool(is_owner),
        "support_tickets": tickets,
        "support_selected_ticket": selected_ticket,
        "support_selected_messages": selected_messages,
        "support_selected_events": selected_events,
        "support_categories": list(SUPPORT_CATEGORIES),
        "support_status_options": [(value, SUPPORT_STATUS_LABELS[value]) for value in SUPPORT_STATUSES],
        "support_owner_unread_count": count_owner_unread(session) if is_owner else 0,
        "support_entity_unread_count": count_entity_unread(session, entity_id) if (not is_owner and entity_id is not None) else 0,
        "support_unread_total": (
            count_owner_unread(session) if is_owner
            else (count_entity_unread(session, entity_id) if entity_id is not None else 0)
        ),
    }
