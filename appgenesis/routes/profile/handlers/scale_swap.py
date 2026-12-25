"""Responder no Home, solicitar, cancelar e aceitar uma troca de escala, e tirar o aviso de aceite (docs/specs/minhas-escalas-v1.md)."""

from __future__ import annotations

from typing import Any

from fastapi import Request, status
from fastapi.responses import RedirectResponse

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings, resolve_menu_key_alias
from appgenesis.routes.profile.handlers.profile_common import _build_post_save_redirect_url_v6, _menu_action_denied_v1
from appgenesis.routes.profile.router import router
from appgenesis.services.scale_actions import apply_scale_swap_v1
from appgenesis.services.session import get_current_user, get_session_entity_id


@router.post("/users/profile/scale-swap")
async def scale_swap(request: Request) -> RedirectResponse:
    form = await request.form()
    menu_key = resolve_menu_key_alias(form.get("menu_key"))
    action = str(form.get("swap_action") or "").strip().lower()
    # Responde-se, aceita-se e vê-se o aviso no Home; pede-se e cancela-se na lista.
    where = {"menu": "home", "target": "#home-summary-card"} if action in {"answer", "accept", "seen"} else {"menu": menu_key or "home"}

    def _redirect(**params: Any) -> RedirectResponse:
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(form, **where, **params), status_code=status.HTTP_303_SEE_OTHER
        )

    if not menu_key or _menu_action_denied_v1(request, menu_key, ("editar",)):
        return _redirect(profile_error="Sem permissão para esta ação neste processo.")
    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        entity_id = get_session_entity_id(request)
        setting = next(
            (row for row in get_sidebar_menu_settings(session, active_entity_id=entity_id)
             if str(row.get("key") or "").strip().lower() == menu_key), None,
        )
        return _redirect(**apply_scale_swap_v1(
            session, entity_id=entity_id, user_id=current_user["id"], menu_key=menu_key,
            menu_config=(setting or {}).get("menu_config"), action=action,
            record_id=str(form.get("record_id") or "").strip(), answer=str(form.get("answer") or ""),
        ))
