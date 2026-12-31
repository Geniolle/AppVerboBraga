"""Adam no app: o mesmo motor, permissões e respostas do site, com o token do aparelho em vez do cookie.

Ativar e configurar o Adam faz-se só no site. Regras: docs/specs/adam-app-v1.md
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from appgenesis.domains.adam import service
from appgenesis.domains.adam.context import Context, build_context
from appgenesis.routes import adam
from appgenesis.routes.mobile_routes import MOBILE_API_PREFIX, MobileRoute, require_actor
from appgenesis.services.process_settings.normalizers import set_menu_request_entity_id_v1
from appgenesis.services.request_cache import request_cache

router = APIRouter(prefix=f"{MOBILE_API_PREFIX}/adam", tags=["mobile"], route_class=MobileRoute)


def load_app_context(request: Request, session: Any) -> Context:
    actor = require_actor(request, session)
    # O middleware le a entidade do cookie; aqui vale a do token. Fica so neste pedido: cada um corre no seu contexto.
    set_menu_request_entity_id_v1(actor.entity_id)
    user = {"id": actor.user_id, "full_name": actor.full_name, "login_email": actor.login_email,
            "entity_user_id": actor.entity_user_id}
    return build_context(session, user, actor.entity_id, request, app=True)


@router.get("/status")
def mobile_adam_status(request: Request) -> dict[str, Any]:
    with request_cache(), adam.SessionLocal() as session:
        ctx = load_app_context(request, session)
        current = service.status(session, ctx)
        available = current["available"]
        return {
            "available": available,
            "voice": current["voice"],
            "capabilities": [{key: item[key] for key in ("key", "label", "fields", "writes")}
                             for item in current["capabilities"]],
            "suggestions": service.suggestions(session, ctx) if available else [],
            "history": current["history"],
        }


@router.get("/form")
def mobile_adam_form(
    request: Request,
    capability: str = Query(max_length=80),
    fields: str = Query("", max_length=400),
    department: str = Query("", max_length=300),
):
    return adam.form_response(request, capability, fields, department, load_app_context)


@router.post("/ask")
def mobile_adam_ask(request: Request, data: adam.Ask):
    return adam.ask_response(request, data, load_app_context)


@router.post("/confirm")
def mobile_adam_confirm(request: Request, data: adam.Confirm):
    return adam.confirm_response(request, data, load_app_context)
