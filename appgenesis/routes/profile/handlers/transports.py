"""Separador Administrativo > Transportes: criar, escolher, liberar e eliminar requests."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import Request, status
from fastapi.responses import RedirectResponse

from appgenesis.db.session import SessionLocal
from appgenesis.routes.profile.router import router
from appgenesis.services.permissions import is_entity_admin_v1
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.transport_requests import (
    TransportError,
    can_use_transports_v1,
    create_request,
    delete_request,
    release_request,
    remove_request_object,
    set_current_request,
    transport_enabled,
)


def _tab_redirect(*, error: str = "", success: str = "", request_id: int | None = None) -> RedirectResponse:
    params = {"menu": "administrativo", "admin_tab": "transportes"}
    if request_id:
        params["transport_request_id"] = str(request_id)
    if error:
        params["error"] = error
    if success:
        params["success"] = success
    return RedirectResponse(url="/users/new?" + urlencode(params) + "#transportes-card", status_code=status.HTTP_303_SEE_OTHER)


def _parse_id(value) -> int | None:
    text_value = str(value or "").strip()
    return int(text_value) if text_value.isdigit() else None


async def _run(request: Request, action) -> RedirectResponse:
    form = await request.form()
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        if not transport_enabled():
            return _tab_redirect(error="Transportes desligados: APP_ENVIRONMENT não está definido neste servidor.")
        entity_id = get_session_entity_id(request)
        # Quem pode gravar configuracao pode gerir as suas requests.
        if not can_use_transports_v1(session, user, entity_id):
            return _tab_redirect(error="Sem permissão para gerir requests de transporte.")
        try:
            success, request_id = action(session, form, user, entity_id)
        except TransportError as error:
            session.rollback()
            return _tab_redirect(error=str(error), request_id=_parse_id(form.get("request_id")))
        session.commit()
        return _tab_redirect(success=success, request_id=request_id)


@router.post("/transportes/create")
async def create_transport_request_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        transport = create_request(session, entity_id=entity_id, user=user, description=form.get("description"))
        return f"Request {transport.code} criada e definida como atual.", transport.id

    return await _run(request, action)


@router.post("/transportes/current")
async def set_current_transport_request_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        transport = set_current_request(
            session, user_id=int(user["id"]), request_id=_parse_id(form.get("request_id")) or 0, entity_id=entity_id
        )
        return f"Request atual: {transport.code}.", transport.id

    return await _run(request, action)


@router.post("/transportes/release")
async def release_transport_request_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        transport = release_request(
            session,
            request_id=_parse_id(form.get("request_id")) or 0,
            user=user,
            entity_id=entity_id,
            can_release=is_entity_admin_v1(session, int(user["id"]), str(user.get("login_email") or ""), entity_id),
        )
        return f"Request {transport.code} liberada.", transport.id

    return await _run(request, action)


@router.post("/transportes/delete")
async def delete_transport_request_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        code = delete_request(
            session, request_id=_parse_id(form.get("request_id")) or 0, user_id=int(user["id"]), entity_id=entity_id
        )
        return f"Request {code} eliminada.", None

    return await _run(request, action)


@router.post("/transportes/remove-object")
async def remove_transport_object_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        request_id = _parse_id(form.get("request_id")) or 0
        item = remove_request_object(
            session,
            request_id=request_id,
            object_id=_parse_id(form.get("object_id")) or 0,
            user_id=int(user["id"]),
            entity_id=entity_id,
        )
        return f"Objeto \"{item.label}\" retirado da request.", request_id

    return await _run(request, action)
