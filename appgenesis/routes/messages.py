from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from appgenesis.db.session import SessionLocal
from appgenesis.domains.adam.context import load_context
from appgenesis.services.access_filter import can_act_on_menu_v1
from appgenesis.services.message_form import message_fields, preview_message
from appgenesis.services.agenda_weekly_summary import SUMMARY_DEFAULTS
from appgenesis.services.whatsapp import send_whatsapp_template_message
from appgenesis.services.whatsapp_settings import (
    public_whatsapp_settings,
    save_whatsapp_settings,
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
async def save_messages_settings(
    request: Request,
    enabled: str = Form(""),
    department_name: str = Form(""),
    phone_number_id: str = Form(""),
    graph_api_version: str = Form(""),
    template_name: str = Form(""),
    template_language: str = Form("pt_PT"),
    test_recipient_phone: str = Form(""),
    intro_text: str = Form(""),
    access_token: str = Form(""),
    clear_access_token: str = Form(""),
    weekday: int = Form(6),
    send_time: str = Form("09:00"),
    timezone: str = Form("Europe/Lisbon"),
    preview_limit: int = Form(3),
    scheduled_enabled: str = Form(""),
    scheduled_recipient: str = Form(""),
):
    form = await request.form()
    with SessionLocal() as session:
        context = _require_messages_admin(request, session)
        try:
            if "meeting_type" in form:
                from appgenesis.menu_settings import get_sidebar_menu_settings

                menus = get_sidebar_menu_settings(session, active_entity_id=context.entity_id)
                fields = message_fields(menus, context.entity_id, {}, [])
                options = next((f["options"] for f in fields if f["key"] == "meeting_type"), [])
                if form["meeting_type"] not in {opt["value"] for opt in options}:
                    raise HTTPException(422, "Selecione um tipo configurado em Mensagens.")
            save_whatsapp_settings(
                session,
                entity_id=context.entity_id,
                enabled=enabled.casefold() in {"1", "true", "on", "yes"},
                department_name=department_name,
                meeting_type=form.get("meeting_type"),
                summary_texts={key: str(form[key]) for key in SUMMARY_DEFAULTS if key in form},
                weekday=weekday, send_time=send_time, timezone=timezone,
                preview_limit=preview_limit, scheduled_recipient=scheduled_recipient,
                scheduled_enabled=scheduled_enabled == "true",
                phone_number_id=phone_number_id,
                graph_api_version=graph_api_version,
                template_name=template_name,
                template_language=template_language,
                test_recipient_phone=test_recipient_phone,
                intro_text=intro_text,
                access_token=access_token,
                clear_access_token=clear_access_token.casefold() in {"1", "true", "on", "yes"},
            )
            session.commit()
        except HTTPException:
            session.rollback()
            raise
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

    success, message_id, _ = send_whatsapp_template_message(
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
