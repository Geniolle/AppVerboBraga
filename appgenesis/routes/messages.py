from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from appgenesis.db.session import SessionLocal
from appgenesis.domains.adam.context import load_context
from appgenesis.services.access_filter import can_act_on_menu_v1
from appgenesis.services.message_form import preview_message
from appgenesis.use_cases.message_values import save_form
from appgenesis.domains.webhooks.agenda_delivery import send_agenda_message
from appgenesis.services.whatsapp_settings import (
    public_whatsapp_settings,
    whatsapp_credentials_for_entity,
)


router = APIRouter(tags=["mensagens"])



def _require_messages_admin(request: Request, session):
    context = load_context(request, session)
    if context.read_only or "sessoes" not in context.visible or not can_act_on_menu_v1(
        session,
        user_id=context.user_id,
        entity_id=context.entity_id,
        menu_key="sessoes",
        action="editar",
    ):
        raise HTTPException(403, "Sem autorização para configurar mensagens nesta entidade.")
    return context


def _redirect(result: str) -> RedirectResponse:
    return RedirectResponse(
        "/users/new?"
        + urlencode({"menu": "sessoes", "admin_tab": "mensagens", "mensagens_result": result})
        + "#mensagens-settings-card",
        status_code=303,
    )


@router.post("/settings/mensagens/save")
async def save_messages_settings(request: Request):
    form = await request.form()
    with SessionLocal() as session:
        context = _require_messages_admin(request, session)
        save_form(session, context.entity_id, context.user_id, form)
        session.commit()
    return _redirect("saved")


@router.post("/settings/mensagens/send-test")
def send_messages_test(request: Request):
    with SessionLocal() as session:
        context = _require_messages_admin(request, session)
        configuration = whatsapp_credentials_for_entity(session, context.entity_id)
        if not configuration["enabled"] or not all(
            configuration.get(key)
            for key in (
                "department_name", "phone_number_id", "template_name", "template_language",
                "access_token", "test_recipient_phone",
            )
        ):
            return _redirect("incomplete")
        if "agenda" not in context.visible or not can_act_on_menu_v1(
            session, user_id=context.user_id, entity_id=context.entity_id, menu_key="agenda", action="exibir"
        ):
            raise HTTPException(403, "Sem acesso à Agenda.")
        message = preview_message(session, context.entity_id, configuration)
    if not message:
        return _redirect("no_meetings")

    success, message_id, _ = send_agenda_message(
        context.entity_id, "test",
        configuration["test_recipient_phone"],
        message,
        access_token=configuration["access_token"],
        phone_number_id=configuration["phone_number_id"],
        graph_api_version=configuration["graph_api_version"],
        template_name=configuration["template_name"],
        template_language=configuration["template_language"],
    )
    return _redirect("sent" if success and message_id else "send_failed")


__all__ = ["router", "public_whatsapp_settings"]
