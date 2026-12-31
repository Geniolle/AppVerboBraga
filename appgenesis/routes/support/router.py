"""Suporte: entidade abre solicitacoes e responde; Owner ve todas e responde/altera o estado."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from starlette import status

from appgenesis.db.session import SessionLocal
from appgenesis.models import Entity, User
from appgenesis.services.access_filter import resolve_allowed_menu_keys_v1
from appgenesis.services.permissions import get_user_entity_permissions, is_entity_admin_v1, support_link_entity_ids_for_user
from appgenesis.services.support_account import get_support_account
from appgenesis.services.session import get_current_user, get_session_entity_id, set_session_entity_context
from appgenesis.services.support_entity_links import (
    close_entity_link,
    create_entity_link,
    get_active_entity_link_by_id,
    record_owner_open,
)
from appgenesis.services.mobile_support_notice import notify_support_event_seguro
from appgenesis.services.support_tickets import (
    add_support_message,
    create_support_ticket,
    get_support_ticket,
    change_support_ticket_status,
    confirm_support_ticket,
)

router = APIRouter()

# Suporte (Casos/Discussao) vive so em Servicos e suporte.
SUPPORT_MENU_KEY = "servicos_e_suporte"


def _redirect(
    ticket_id: int | str = "",
    success: str = "",
    error: str = "",
    discussion: bool = False,
) -> RedirectResponse:
    query: dict[str, str] = {"menu": SUPPORT_MENU_KEY}
    if ticket_id:
        query["support_ticket"] = str(ticket_id)
    if success:
        query["support_success"] = success
    if error:
        query["support_error"] = error
    anchor = "#suporte-discussao-card" if discussion else "#suporte-card"
    return RedirectResponse(
        url="/users/new?" + urlencode(query) + anchor,
        status_code=status.HTTP_303_SEE_OTHER,
    )


NO_ACCESS_ERROR = "Sem acesso ao suporte."


def _has_support_menu(session, user_id: int, entity_id: int | None) -> bool:
    """Abrir, responder e confirmar pede o menu Serviços e suporte dado por função."""
    system_type = session.scalar(select(User.system_type).where(User.id == user_id))
    return SUPPORT_MENU_KEY in resolve_allowed_menu_keys_v1(
        session, entity_id=entity_id, user_system_type=system_type, user_id=user_id
    )


def _login_redirect() -> RedirectResponse:
    return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)


@router.post("/users/support/tickets")
def create_support_ticket_handler(
    request: Request,
    subject: str = Form(""),
    category: str = Form(""),
    related_menu_key: str = Form(""),
    body: str = Form(""),
) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        if entity_id is None:
            return _redirect(error="Selecione a entidade para enviar a solicitação.")
        if not _has_support_menu(session, user["id"], entity_id):
            return _redirect(error=NO_ACCESS_ERROR)
        try:
            ticket_id = create_support_ticket(
                session,
                entity_id=entity_id,
                user_id=user["id"],
                user_name=user.get("full_name") or user["login_email"],
                user_email=user["login_email"],
                subject=subject,
                category=category,
                body=body,
                related_menu_key=related_menu_key,
            )
        except ValueError as error:
            session.rollback()
            return _redirect(error=str(error))
        session.commit()
        notify_support_event_seguro(session, ticket_id=ticket_id, from_owner=False)
    # Nova solicitação volta para Casos.
    return _redirect(success="Solicitação enviada.")


@router.post("/users/support/tickets/{ticket_id}/messages")
def reply_support_ticket_handler(
    request: Request,
    ticket_id: str,
    body: str = Form(""),
) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        permissions = get_user_entity_permissions(session, user["id"], user["login_email"], entity_id)
        is_owner = bool(permissions.get("can_manage_tenant_structure"))
        scope_entity_id = None if is_owner else entity_id
        if scope_entity_id is None and not is_owner:
            return _redirect(error="Selecione a entidade para responder.")
        if not is_owner and not _has_support_menu(session, user["id"], entity_id):
            return _redirect(error=NO_ACCESS_ERROR)
        row = get_support_ticket(session, ticket_id=ticket_id, entity_id=scope_entity_id)
        if row is None:
            return _redirect(error="Solicitação não encontrada.")
        try:
            add_support_message(
                session,
                ticket=row,
                user_id=user["id"],
                user_name=user.get("full_name") or user["login_email"],
                is_owner=is_owner,
                body=body,
            )
        except ValueError as error:
            session.rollback()
            return _redirect(row.id, error=str(error), discussion=True)
        session.commit()
        notify_support_event_seguro(session, ticket_id=row.id, from_owner=is_owner)
    return _redirect(ticket_id, success="Mensagem enviada.", discussion=True)


@router.post("/users/support/tickets/{ticket_id}/status")
def change_support_ticket_status_handler(
    request: Request,
    ticket_id: str,
    status_value: str = Form("", alias="status"),
) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        permissions = get_user_entity_permissions(
            session, user["id"], user["login_email"], get_session_entity_id(request)
        )
        if not permissions.get("can_manage_tenant_structure"):
            return _redirect(ticket_id, error="Apenas o Owner pode alterar o estado.", discussion=True)
        row = get_support_ticket(session, ticket_id=ticket_id, entity_id=None)
        if row is None:
            return _redirect(error="Solicitação não encontrada.")
        try:
            change_support_ticket_status(
                session,
                ticket=row,
                status=status_value,
                actor_user_id=user["id"],
                actor_name=user.get("full_name") or user["login_email"],
            )
        except ValueError as error:
            session.rollback()
            return _redirect(row.id, error=str(error), discussion=True)
        session.commit()
    return _redirect(ticket_id, success="Estado atualizado.", discussion=True)


@router.post("/users/support/tickets/{ticket_id}/confirm")
def confirm_support_ticket_handler(
    request: Request,
    ticket_id: str,
) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        if entity_id is None:
            return _redirect(error="Selecione a entidade para confirmar.")
        if not _has_support_menu(session, user["id"], entity_id):
            return _redirect(error=NO_ACCESS_ERROR)
        row = get_support_ticket(session, ticket_id=ticket_id, entity_id=entity_id)
        if row is None:
            return _redirect(error="Solicitação não encontrada.")
        try:
            confirm_support_ticket(
                session,
                ticket=row,
                actor_user_id=user["id"],
                actor_name=user.get("full_name") or user["login_email"],
            )
        except ValueError as error:
            session.rollback()
            return _redirect(row.id, error=str(error), discussion=True)
        session.commit()
    return _redirect(ticket_id, success="Pedido confirmado e fechado.", discussion=True)


SUPPORT_LINKS_ANCHOR = "#suporte-ligacoes-card"


def _links_redirect(success: str = "", error: str = "") -> RedirectResponse:
    query: dict[str, str] = {"menu": SUPPORT_MENU_KEY}
    if success:
        query["support_success"] = success
    if error:
        query["support_error"] = error
    return RedirectResponse(
        url="/users/new?" + urlencode(query) + SUPPORT_LINKS_ANCHOR,
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/users/support/links")
def create_support_link_handler(request: Request, days: str = Form("")) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        if entity_id is None or not is_entity_admin_v1(session, user["id"], user["login_email"], entity_id):
            return _links_redirect(error="Somente o administrador da entidade pode liberar o acesso.")
        try:
            create_entity_link(
                session,
                entity_id=entity_id,
                days=days,
                actor_user_id=user["id"],
                actor_name=user.get("full_name") or user["login_email"],
            )
        except ValueError as error:
            session.rollback()
            return _links_redirect(error=str(error))
        session.commit()
    return _links_redirect(success="Acesso ao suporte Genesis liberado.")


@router.post("/users/support/links/{link_id}/encerrar")
def close_support_link_handler(request: Request, link_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        if entity_id is None or not is_entity_admin_v1(session, user["id"], user["login_email"], entity_id):
            return _links_redirect(error="Somente o administrador da entidade pode encerrar o acesso.")
        if not link_id.isdigit():
            return _links_redirect(error="Ligação não encontrada.")
        try:
            close_entity_link(
                session,
                entity_id=entity_id,
                link_id=int(link_id),
                actor_user_id=user["id"],
                actor_name=user.get("full_name") or user["login_email"],
            )
        except ValueError as error:
            session.rollback()
            return _links_redirect(error=str(error))
        session.commit()
    return _links_redirect(success="Acesso encerrado.")


@router.post("/users/support/links/{link_id}/abrir")
def open_support_link_handler(request: Request, link_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        if not link_id.isdigit():
            return _links_redirect(error="Ligação não encontrada.")
        link = get_active_entity_link_by_id(session, link_id=int(link_id))
        if link is None or int(link.entity_id) not in support_link_entity_ids_for_user(session, user["id"]):
            return _links_redirect(error="Esta ligação não está ativa.")
        entity = session.get(Entity, int(link.entity_id))
        set_session_entity_context(
            request,
            {"id": int(entity.id), "name": entity.name or "", "logo_url": entity.logo_url or ""},
        )
        request.session["support_link_entity_id"] = int(entity.id)
        support_account = get_support_account(session, int(entity.id))
        record_owner_open(
            session,
            link=link,
            actor_user_id=user["id"],
            actor_name=user.get("full_name") or user["login_email"],
            support_login=support_account.login_email if support_account is not None else "",
        )
        session.commit()
    return RedirectResponse(url="/users/new?menu=home", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/users/support/links/sair")
def exit_support_link_handler(request: Request) -> RedirectResponse:
    request.session.pop("support_link_entity_id", None)
    request.session.pop("entity_id", None)
    request.session.pop("entity_name", None)
    request.session.pop("entity_logo_url", None)
    return RedirectResponse(url="/users/new?menu=home", status_code=status.HTTP_303_SEE_OTHER)
