"""Simular numa escala recusada: nomes que podem ocupar o lugar (docs/specs/escala-simular-v1.md)."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings, resolve_menu_key_alias
from appgenesis.routes.profile.handlers.profile_common import _menu_action_denied_v1
from appgenesis.routes.profile.router import router
from appgenesis.services.scale_simulate import simulate_candidates
from appgenesis.services.session import get_current_user, get_session_entity_id


@router.get("/users/profile/scale-simulate")
async def scale_simulate(request: Request) -> JSONResponse:
    menu_key = resolve_menu_key_alias(request.query_params.get("menu_key"))
    record_id = str(request.query_params.get("record_id") or "").strip()
    if not menu_key or _menu_action_denied_v1(request, menu_key, ("editar",)):
        return JSONResponse({"message": "Sem permissão para esta ação neste processo."}, status_code=403)
    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return JSONResponse({"message": "Efetue login para continuar."}, status_code=401)
        entity_id = get_session_entity_id(request)
        menu_settings = get_sidebar_menu_settings(session, active_entity_id=entity_id)
        try:
            names = simulate_candidates(
                session, entity_id=entity_id, user_id=current_user["id"], menu_settings=menu_settings,
                menu_key=menu_key, record_id=record_id,
            )
        except ValueError as exc:
            return JSONResponse({"message": str(exc)}, status_code=422)
    return JSONResponse({"names": names})
