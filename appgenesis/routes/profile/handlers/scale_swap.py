"""Responder no Home, solicitar, cancelar e aceitar uma troca de escala, e tirar o aviso de aceite (docs/specs/minhas-escalas-v1.md)."""

from __future__ import annotations

from typing import Any

from fastapi import Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings, resolve_menu_key_alias
from appgenesis.routes.profile.handlers.profile_common import _build_post_save_redirect_url_v6, _menu_action_denied_v1
from appgenesis.routes.profile.router import router
from appgenesis.services.own_records_view import save_own_answer
from appgenesis.services.scale_swaps import accept_swap, can_answer_v1, dismiss_accepted, request_swap
from appgenesis.services.session import get_current_user, get_session_entity_id


def apply_scale_swap_v1(
    session: Session, *, entity_id: int | None, user_id: int, menu_key: str, menu_config: Any, action: str, record_id: str,
    answer: str = "",
) -> dict[str, str]:
    """{profile_success|profile_error: mensagem}. Grava só quando corre bem."""
    who = {"entity_id": entity_id, "menu_config": menu_config}
    if action not in {"answer", "request", "cancel", "accept", "seen"} or not can_answer_v1(
        session, user_id=user_id, menu_key=menu_key, **who
    ):
        return {"profile_error": "Sem permissão para esta ação neste processo."}
    try:
        if action == "answer":
            if not save_own_answer(session, viewer_user_id=user_id, record_id=record_id, answer=answer, **who):
                raise ValueError("Esta escala já não é sua.")
            message = "Resposta guardada com sucesso."
        elif action == "accept":
            day = accept_swap(session, viewer_user_id=user_id, record_id=record_id, **who)
            message = f"Troca aceite: a escala de {day} é sua e já está confirmada."
        elif action == "seen":
            dismiss_accepted(session, viewer_user_id=user_id, record_id=record_id, **who)
            message = ""
        else:
            request_swap(session, viewer_user_id=user_id, record_id=record_id, cancel=action == "cancel", **who)
            message = "Pedido de troca cancelado." if action == "cancel" else (
                "Troca solicitada. Até alguém aceitar, a escala continua a ser sua."
            )
    except ValueError as exc:
        session.rollback()
        return {"profile_error": str(exc)}
    session.commit()
    return {"profile_success": message} if message else {}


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
