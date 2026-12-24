"""Ausências em dias de escala: o líder escolhe quem fica no lugar e a pessoa tira o aviso (minhas-escalas-v1.md)."""

from __future__ import annotations

from typing import Any

from fastapi import Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings, resolve_menu_key_alias
from appgenesis.routes.profile.handlers.profile_common import _build_post_save_redirect_url_v6, _menu_action_denied_v1
from appgenesis.routes.profile.router import router
from appgenesis.services.scale_absences import dismiss_confirmed, replace_absent
from appgenesis.services.session import get_current_user, get_session_entity_id

# Trocar a pessoa é editar a Escala; tirar o aviso é de quem marca ausências.
_REQUIRED = {"replace": ("editar",), "seen": ("criar",)}


def apply_scale_absence_v1(
    session: Session, *, entity_id: int | None, user_id: int, menu_key: str, action: str, record_id: str,
    choices: dict[str, str], menu_settings: Any,
) -> dict[str, str]:
    """{profile_success|profile_error: mensagem}. Grava só quando corre bem."""
    if action not in _REQUIRED or entity_id is None:
        return {"profile_error": "Sem permissão para esta ação neste processo."}
    who = {"entity_id": entity_id, "user_id": user_id, "record_id": record_id, "menu_settings": menu_settings}
    try:
        if action == "replace":
            message = replace_absent(session, scale_menu=menu_key, choices=choices, **who)
        else:
            dismiss_confirmed(session, menu_key=menu_key, **who)
            message = ""
    except ValueError as exc:
        session.rollback()
        return {"profile_error": str(exc)}
    session.commit()
    return {"profile_success": message} if message else {}


@router.post("/users/profile/scale-absence")
async def scale_absence(request: Request) -> RedirectResponse:
    form = await request.form()
    menu_key = resolve_menu_key_alias(form.get("menu_key"))
    action = str(form.get("absence_action") or "").strip().lower()

    def _redirect(**params: Any) -> RedirectResponse:
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(form, menu="home", target="#home-summary-card", **params),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if not menu_key or action not in _REQUIRED or _menu_action_denied_v1(request, menu_key, _REQUIRED[action]):
        return _redirect(profile_error="Sem permissão para esta ação neste processo.")
    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        entity_id = get_session_entity_id(request)
        return _redirect(**apply_scale_absence_v1(
            session, entity_id=entity_id, user_id=current_user["id"], menu_key=menu_key,
            action=action, record_id=str(form.get("record_id") or "").strip(),
            menu_settings=get_sidebar_menu_settings(session, active_entity_id=entity_id),
            choices={
                key.removeprefix("person__"): str(value).strip()
                for key, value in form.items() if key.startswith("person__")
            },
        ))
