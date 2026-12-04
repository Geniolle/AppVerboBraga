"""Suporte: entidade abre solicitacoes e responde; Owner ve todas e responde/altera o estado."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from starlette import status

from appgenesis.db.session import SessionLocal
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.support_tickets import (
    add_support_message,
    create_support_ticket,
    get_support_ticket,
    change_support_ticket_status,
    confirm_support_ticket,
)

router = APIRouter()

SUPPORT_MENU_KEYS = ("administrativo", "servicos_e_suporte")


def _safe_menu(raw: object) -> str:
    clean = raw.strip().lower() if isinstance(raw, str) else ""
    return clean if clean in SUPPORT_MENU_KEYS else "administrativo"


def _redirect(
    ticket_id: int | str = "",
    success: str = "",
    error: str = "",
    menu: str = "administrativo",
    discussion: bool = False,
) -> RedirectResponse:
    query: dict[str, str] = {"menu": menu}
    if menu == "administrativo":
        query["admin_tab"] = "suporte"
    if ticket_id:
        query["support_ticket"] = str(ticket_id)
    if success:
        query["support_success"] = success
    if error:
        query["support_error"] = error
    anchor = "#suporte-discussao-card" if discussion and menu == "servicos_e_suporte" else "#suporte-card"
    return RedirectResponse(
        url="/users/new?" + urlencode(query) + anchor,
        status_code=status.HTTP_303_SEE_OTHER,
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
    return_menu: str = Form("administrativo"),
) -> RedirectResponse:
    menu = _safe_menu(return_menu)
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        if entity_id is None:
            return _redirect(error="Selecione a entidade para enviar a solicitação.", menu=menu)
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
            return _redirect(error=str(error), menu=menu)
        session.commit()
    # Nova solicitação volta para Início; só admin seleciona o ticket recém-criado.
    return _redirect(ticket_id if menu == "administrativo" else "", success="Solicitação enviada.", menu=menu)


@router.post("/users/support/tickets/{ticket_id}/messages")
def reply_support_ticket_handler(
    request: Request,
    ticket_id: str,
    body: str = Form(""),
    return_menu: str = Form("administrativo"),
) -> RedirectResponse:
    menu = _safe_menu(return_menu)
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        permissions = get_user_entity_permissions(session, user["id"], user["login_email"], entity_id)
        is_owner = bool(permissions.get("can_manage_tenant_structure"))
        scope_entity_id = None if is_owner else entity_id
        if scope_entity_id is None and not is_owner:
            return _redirect(error="Selecione a entidade para responder.", menu=menu)
        row = get_support_ticket(session, ticket_id=ticket_id, entity_id=scope_entity_id)
        if row is None:
            return _redirect(error="Solicitação não encontrada.", menu=menu)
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
            return _redirect(row.id, error=str(error), menu=menu, discussion=True)
        session.commit()
    return _redirect(ticket_id, success="Mensagem enviada.", menu=menu, discussion=True)


@router.post("/users/support/tickets/{ticket_id}/status")
def change_support_ticket_status_handler(
    request: Request,
    ticket_id: str,
    status_value: str = Form("", alias="status"),
    return_menu: str = Form("administrativo"),
) -> RedirectResponse:
    menu = _safe_menu(return_menu)
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        permissions = get_user_entity_permissions(
            session, user["id"], user["login_email"], get_session_entity_id(request)
        )
        if not permissions.get("can_manage_tenant_structure"):
            return _redirect(ticket_id, error="Apenas o Owner pode alterar o estado.", menu=menu, discussion=True)
        row = get_support_ticket(session, ticket_id=ticket_id, entity_id=None)
        if row is None:
            return _redirect(error="Solicitação não encontrada.", menu=menu)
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
            return _redirect(row.id, error=str(error), menu=menu, discussion=True)
        session.commit()
    return _redirect(ticket_id, success="Estado atualizado.", menu=menu, discussion=True)


@router.post("/users/support/tickets/{ticket_id}/confirm")
def confirm_support_ticket_handler(
    request: Request,
    ticket_id: str,
    return_menu: str = Form("administrativo"),
) -> RedirectResponse:
    menu = _safe_menu(return_menu)
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return _login_redirect()
        entity_id = get_session_entity_id(request)
        if entity_id is None:
            return _redirect(error="Selecione a entidade para confirmar.", menu=menu)
        row = get_support_ticket(session, ticket_id=ticket_id, entity_id=entity_id)
        if row is None:
            return _redirect(error="Solicitação não encontrada.", menu=menu)
        try:
            confirm_support_ticket(
                session,
                ticket=row,
                actor_user_id=user["id"],
                actor_name=user.get("full_name") or user["login_email"],
            )
        except ValueError as error:
            session.rollback()
            return _redirect(row.id, error=str(error), menu=menu, discussion=True)
        session.commit()
    return _redirect(ticket_id, success="Pedido confirmado e fechado.", menu=menu, discussion=True)
