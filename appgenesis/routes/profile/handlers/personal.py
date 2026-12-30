from __future__ import annotations

from fastapi import (
    Request,
    status,
)
from fastapi.responses import RedirectResponse
from appgenesis.db.session import SessionLocal
from appgenesis.domains.meu_perfil.use_cases import (
    UpdateWhatsappVerificationFailure,
    execute_verify_whatsapp_profile,
)
from appgenesis.menu_settings import (
    MENU_MEU_PERFIL_KEY,
    get_sidebar_menu_settings,
)
from appgenesis.services.page import build_users_new_url
from appgenesis.services.personal_profile_save import save_personal_profile_v1
from appgenesis.services.session import get_current_user
from appgenesis.services.session import get_session_entity_id
from appgenesis.routes.profile.router import router
from appgenesis.routes.profile.handlers.profile_common import (
    _build_post_save_redirect_url_v6,
    _menu_action_denied_v1,
)


@router.post("/users/profile/personal")
async def update_personal_profile(request: Request) -> RedirectResponse:
    submitted_form = await request.form()
    if _menu_action_denied_v1(request, MENU_MEU_PERFIL_KEY, ("editar",)):
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, profile_error="Sem permissão para editar Meus dados."),
            status_code=status.HTTP_303_SEE_OTHER,
        )
    # APPGENESIS_KEEP_CURRENT_PROCESS_AFTER_PROFILE_SAVE_V1_START
    # Este endpoint grava sempre dados do Meu perfil. Depois de gravar,
    # o utilizador deve continuar no Meu perfil e na aba onde estava.
    redirect_menu = MENU_MEU_PERFIL_KEY
    redirect_target = str(submitted_form.get("target") or "#perfil-pessoal-card").strip() or "#perfil-pessoal-card"
    redirect_profile_section = str(submitted_form.get("profile_section") or "").strip().lower()
    # APPGENESIS_KEEP_CURRENT_PROCESS_AFTER_PROFILE_SAVE_V1_END
    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )
        result = save_personal_profile_v1(
            session,
            user_id=current_user["id"],
            entity_id=get_session_entity_id(request),
            submitted_form=submitted_form,
            menu_settings=get_sidebar_menu_settings(session),
        )

    if not result.ok:
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, profile_error=result.message, profile_tab="pessoal"),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    request.session["user_name"] = result.full_name
    request.session["login_email"] = result.login_email
    request.session["user_email"] = result.login_email
    return RedirectResponse(
        url=_build_post_save_redirect_url_v6(submitted_form, profile_success=result.message,
            profile_tab="pessoal",
            menu=redirect_menu,
            target=redirect_target,
            profile_section=redirect_profile_section,
        ),
        status_code=status.HTTP_303_SEE_OTHER,
    )

@router.post("/users/profile/whatsapp/verify")
def verify_whatsapp_profile(request: Request) -> RedirectResponse:
    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )

        result = execute_verify_whatsapp_profile(session, current_user["id"])

    if isinstance(result, UpdateWhatsappVerificationFailure):
        return RedirectResponse(
            url=build_users_new_url(
                profile_error=result.error,
                profile_tab="pessoal",
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(
        url=build_users_new_url(
            profile_success=result.success,
            profile_tab="pessoal",
        ),
        status_code=status.HTTP_303_SEE_OTHER,
    )
