"""Separador Administrativo > Transportes: criar, escolher, liberar e eliminar requests."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import Request, status
from fastapi.responses import JSONResponse, RedirectResponse, Response

from appgenesis.db.session import SessionLocal
from appgenesis.routes.profile.router import router
from appgenesis.models.entity import Entity
from appgenesis.services.auth import is_admin_user
from appgenesis.services.permissions import is_entity_admin_v1
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.transport_imports import (
    apply_import,
    build_state_file,
    build_transport_file,
    create_alignment_request,
    cancel_import,
    preview_import,
    undo_import,
)
from appgenesis.services.transport_delivery import deliver_request, receive_delivery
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


def _tab_redirect(
    *, error: str = "", success: str = "", request_id: int | None = None, import_id: int | None = None
) -> RedirectResponse:
    params = {"menu": "administrativo", "admin_tab": "transportes"}
    if request_id:
        params["transport_request_id"] = str(request_id)
    if import_id:
        params["transport_import_id"] = str(import_id)
    if error:
        params["error"] = error
    if success:
        params["success"] = success
    return RedirectResponse(url="/users/new?" + urlencode(params) + "#transportes-card", status_code=status.HTTP_303_SEE_OTHER)


def _parse_id(value) -> int | None:
    text_value = str(value or "").strip()
    return int(text_value) if text_value.isdigit() else None


async def _run(request: Request, action, *, is_async: bool = False, import_scoped: bool = False) -> RedirectResponse:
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
            success, request_id = await action(session, form, user, entity_id) if is_async else action(
                session, form, user, entity_id
            )
        except TransportError as error:
            session.rollback()
            return _tab_redirect(
                error=str(error),
                request_id=_parse_id(form.get("request_id")),
                import_id=_parse_id(form.get("import_id")),
            )
        session.commit()
        if import_scoped:
            return _tab_redirect(success=success, import_id=request_id)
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
    form = await request.form()
    request_id = _parse_id(form.get("request_id")) or 0
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        entity_id = get_session_entity_id(request)
        can_release = is_entity_admin_v1(session, int(user["id"]), str(user.get("login_email") or ""), entity_id)
        if not transport_enabled() or not can_release:
            return _tab_redirect(error="Só o administrador da entidade pode liberar requests.", request_id=request_id)
        try:
            transport = release_request(
                session, request_id=request_id, user=user, entity_id=entity_id, can_release=can_release,
                destination_environment=str(form.get("destination_environment") or "").strip().lower(),
            )
            session.commit()
        except TransportError as error:
            session.rollback()
            return _tab_redirect(error=str(error), request_id=request_id)
        try:
            deliver_request(session, request_id=transport.id, entity_id=entity_id, destination=transport.destination_environment or "")
            session.commit()
            return _tab_redirect(success=f"Request {transport.code} liberada e entregue para revisão no {transport.destination_environment}.", request_id=transport.id)
        except TransportError as error:
            session.rollback()
            failed = session.get(type(transport), transport.id)
            if failed is not None:
                failed.delivery_status = "falhou"
                failed.delivery_error = str(error)[:500]
                session.commit()
            return _tab_redirect(success=f"Request {transport.code} foi liberada, mas o envio direto falhou. Pode tentar novamente.", request_id=transport.id)


@router.post("/transportes/deliver")
async def retry_transport_delivery_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        if not is_entity_admin_v1(session, int(user["id"]), str(user.get("login_email") or ""), entity_id):
            raise TransportError("Só o administrador da entidade pode reenviar requests.")
        request_id = _parse_id(form.get("request_id")) or 0
        from appgenesis.models.transport import TransportRequest

        transport = session.get(TransportRequest, request_id)
        if transport is None or transport.destination_environment is None:
            raise TransportError("Request sem destino de entrega configurado.")
        deliver_request(session, request_id=request_id, entity_id=entity_id, destination=transport.destination_environment)
        return f"Request {transport.code} entregue para revisão no destino.", request_id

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


# ---------------------------------------------------------------------------
# Fase 2: ficheiro da request e importacao noutro ambiente
# ---------------------------------------------------------------------------


def _import_rights(session, user, entity_id) -> dict:
    user_id, email = int(user["id"]), str(user.get("login_email") or "")
    return {
        "user_entity_number": session.get(Entity, entity_id).entity_number if entity_id else None,
        "is_owner_admin": is_admin_user(session, user_id, email),
        "is_entity_admin": is_entity_admin_v1(session, user_id, email, entity_id),
    }


@router.get("/transportes/download")
async def download_transport_request_handler(request: Request, request_id: str = "") -> Response:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        entity_id = get_session_entity_id(request)
        if not transport_enabled() or not can_use_transports_v1(session, user, entity_id):
            return _tab_redirect(error="Sem permissão para descarregar requests de transporte.")
        try:
            filename, content = build_transport_file(session, request_id=_parse_id(request_id) or 0, entity_id=entity_id)
        except TransportError as error:
            return _tab_redirect(error=str(error), request_id=_parse_id(request_id))
    return Response(
        content=content.encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/transportes/import")
async def import_transport_request_handler(request: Request) -> RedirectResponse:
    async def action(session, form, user, entity_id):
        upload = form.get("transport_file")
        if upload is None or not hasattr(upload, "read"):
            raise TransportError("Escolha o ficheiro .json da request.")
        record = preview_import(
            session, raw=await upload.read(), entity_id=entity_id, user=user, **_import_rights(session, user, entity_id)
        )
        if record.status == "comparacao":
            return f"Comparação com o estado de {record.source_environment} pronta (só leitura).", record.id
        return f"Ficheiro de {record.request_code} verificado: reveja as diferenças e aplique.", record.id

    return await _run(request, action, is_async=True, import_scoped=True)


@router.post("/transportes/import/review")
async def review_received_transport_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        rights = _import_rights(session, user, entity_id)
        import_id = _parse_id(form.get("import_id")) or 0
        from appgenesis.models.transport import TransportImport

        record = session.get(TransportImport, import_id)
        if record is None or record.entity_id != entity_id or record.status != "recebida":
            raise TransportError("Entrega não encontrada ou já revista.")
        reviewed = preview_import(
            session, raw=record.content.encode("utf-8"), entity_id=entity_id, user=user,
            existing_import_id=record.id, **rights,
        )
        return f"Request {reviewed.request_code} revista: confirme as diferenças antes de aplicar.", reviewed.id

    return await _run(request, action, import_scoped=True)


@router.post("/internal/transportes/receive-v1")
async def receive_transport_delivery_handler(request: Request):
    raw = await request.body()
    try:
        with SessionLocal() as session:
            record = receive_delivery(
                session, raw=raw, timestamp=request.headers.get("x-transport-timestamp", ""),
                signature=request.headers.get("x-transport-signature", ""),
            )
            accepted_status = record.status
            session.commit()
    except TransportError as error:
        return JSONResponse({"detail": str(error)}, status_code=400)
    return JSONResponse({"status": accepted_status}, status_code=202)


@router.post("/transportes/import/apply")
async def apply_transport_import_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        record = apply_import(
            session, import_id=_parse_id(form.get("import_id")) or 0, entity_id=entity_id, **_import_rights(session, user, entity_id)
        )
        return f"Importação de {record.request_code} aplicada.", record.id

    return await _run(request, action, import_scoped=True)


@router.post("/transportes/import/cancel")
async def cancel_transport_import_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        record = cancel_import(session, import_id=_parse_id(form.get("import_id")) or 0, entity_id=entity_id)
        return f"Importação de {record.request_code} cancelada.", record.id

    return await _run(request, action, import_scoped=True)


@router.post("/transportes/import/undo")
async def undo_transport_import_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        rights = _import_rights(session, user, entity_id)
        record = undo_import(
            session,
            import_id=_parse_id(form.get("import_id")) or 0,
            entity_id=entity_id,
            can_import=rights["is_owner_admin"] or rights["is_entity_admin"],
        )
        return f"Importação de {record.request_code} desfeita.", record.id

    return await _run(request, action, import_scoped=True)


# ---------------------------------------------------------------------------
# Fase 3: estado completo (comparar ambientes) e request de alinhamento
# ---------------------------------------------------------------------------


@router.get("/transportes/state")
async def download_transport_state_handler(request: Request) -> Response:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        entity_id = get_session_entity_id(request)
        rights = _import_rights(session, user, entity_id) if transport_enabled() else {}
        if not (rights.get("is_owner_admin") or rights.get("is_entity_admin")):
            return _tab_redirect(error="Só o administrador da entidade pode exportar o estado.")
        try:
            filename, content = build_state_file(session)
        except TransportError as error:
            return _tab_redirect(error=str(error))
    return Response(
        content=content.encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/transportes/alignment")
async def create_alignment_request_handler(request: Request) -> RedirectResponse:
    def action(session, form, user, entity_id):
        transport, skipped = create_alignment_request(
            session, entity_id=entity_id, user=user, description=form.get("description"), **_import_rights(session, user, entity_id)
        )
        note = f" {skipped} objeto(s) ficaram de fora por estarem noutra request aberta." if skipped else ""
        return f"Request de alinhamento {transport.code} criada.{note} Reveja, libere e importe no outro ambiente.", transport.id

    return await _run(request, action)
