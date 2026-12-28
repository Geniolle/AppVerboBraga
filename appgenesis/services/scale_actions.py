"""O que se decide no Home sobre a escala: responder, trocar e tirar avisos (docs/specs/minhas-escalas-v1.md).

Usado pelo site e pelo app. Quem chama confirma antes a acao do perfil no menu.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from appgenesis.services.own_records_view import save_own_answer
from appgenesis.services.scale_absences import dismiss_confirmed, leader_confirm_absence
from appgenesis.services.scale_swaps import accept_swap, can_answer_v1, dismiss_accepted, request_swap

# Tirar o aviso é de quem marca ausências.
ABSENCE_REQUIRED = {"seen": ("criar",), "leader_confirm": ("editar", "criar")}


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


def apply_scale_absence_v1(
    session: Session, *, entity_id: int | None, user_id: int, menu_key: str, action: str, record_id: str,
    menu_settings: Any,
) -> dict[str, str]:
    """{} se correu bem, senão {profile_error: mensagem}."""
    if action not in ABSENCE_REQUIRED or entity_id is None:
        return {"profile_error": "Sem permissão para esta ação neste processo."}
    try:
        if action == "leader_confirm":
            leader_confirm_absence(
                session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, record_id=record_id,
                menu_settings=menu_settings,
            )
        else:
            dismiss_confirmed(
                session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, record_id=record_id,
                menu_settings=menu_settings,
            )
    except ValueError as exc:
        session.rollback()
        return {"profile_error": str(exc)}
    session.commit()
    return {}


__all__ = ["ABSENCE_REQUIRED", "apply_scale_absence_v1", "apply_scale_swap_v1"]
