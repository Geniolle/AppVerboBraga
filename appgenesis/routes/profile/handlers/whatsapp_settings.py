from __future__ import annotations

from urllib.parse import urlencode

from fastapi import Form, Request, status
from fastapi.responses import RedirectResponse

from appgenesis.db.session import SessionLocal
from appgenesis.routes.profile.router import router
from appgenesis.services.permissions import is_entity_admin_v1
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.whatsapp_entity_settings import WhatsAppSettingsError, save_whatsapp_settings_v1


def _messages_redirect(*, success: str = "", error: str = "") -> RedirectResponse:
    params = {"menu": "sessoes", "admin_tab": "mensagens"}
    if success:
        params["success"] = success
    if error:
        params["error"] = error
    return RedirectResponse(
        url="/users/new?" + urlencode(params) + "#mensagens-settings-card",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/settings/whatsapp/messages")
def save_whatsapp_entity_settings_handler(
    request: Request,
    graph_api_version: str = Form(""),
    phone_number_id: str = Form(""),
    access_token: str = Form(""),
    test_recipient_phone: str = Form(""),
    template_name: str = Form(""),
    template_language: str = Form(""),
    is_enabled: str = Form(""),
) -> RedirectResponse:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_303_SEE_OTHER)
        entity_id = get_session_entity_id(request)
        if not is_entity_admin_v1(session, int(user["id"]), str(user.get("login_email") or ""), entity_id):
            return _messages_redirect(error="Sem permissão para gerir esta configuração.")
        try:
            save_whatsapp_settings_v1(
                session,
                entity_id=int(entity_id),
                graph_api_version=graph_api_version,
                phone_number_id=phone_number_id,
                access_token=access_token,
                test_recipient_phone=test_recipient_phone,
                template_name=template_name,
                template_language=template_language,
                is_enabled=is_enabled.strip().lower() in {"1", "true", "on", "sim"},
            )
            session.commit()
        except WhatsAppSettingsError as exc:
            session.rollback()
            return _messages_redirect(error=str(exc))
        return _messages_redirect(success="Configuração WhatsApp guardada para esta entidade.")
