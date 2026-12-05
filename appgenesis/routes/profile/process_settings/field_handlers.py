import json

from fastapi import Request, Form, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from appgenesis.routes.profile.router import router

from appgenesis.menu_settings import (
    resolve_menu_key_alias,
    update_sidebar_menu_label,
    update_sidebar_menu_process_fields,
)
from appgenesis.services.process_settings.additional_field_service import (
    update_sidebar_menu_additional_field_layout_v1,
)
from appgenesis.services.process_settings.field_service import (
    update_sidebar_menu_icon_v1,
    update_sidebar_menu_session_v1,
)
from appgenesis.db.session import SessionLocal
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.access_filter import MENU_SESSOES_KEY_V1, can_act_on_menu_v1

from appgenesis.routes.profile.process_settings.common import (
    _build_settings_redirect_url,
    _build_settings_editor_stay_redirect_url_v1,
)

@router.post("/settings/menu/process-fields", response_class=HTMLResponse, response_model=None)
def edit_sidebar_menu_process_fields_handler(
    request: Request,
    menu_key: str = Form(...),
    visible_fields: list[str] = Form(default=[]),
    visible_headers: list[str] = Form(default=[]),
    visible_rows_json: str = Form(""),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse | JSONResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)
    # Gravacao AJAX (JS): responde JSON, sem redirect nem recarregamento da pagina.
    is_ajax_save = request.headers.get("x-requested-with") == "appgenesis-ajax-save"

    with SessionLocal() as session:
        current_user = get_current_user(request, session)

        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )

        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            if is_ajax_save:
                return JSONResponse({"ok": False, "error": "Sem permissão para alterar definições do menu."}, status_code=403)
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para alterar definições do menu.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-config",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )


        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            if is_ajax_save:
                return JSONResponse({"ok": False, "error": "Sem permissão para configurar campos do processo."}, status_code=403)
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para configurar campos do processo.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-config",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        # APPGENESIS_PROCESS_FIELDS_HEADER_ROWS_JSON_V4_START
        clean_visible_fields: list[str] = []
        clean_visible_headers: list[str] = []
        seen_visible_fields: set[str] = set()

        raw_rows_json_text = str(visible_rows_json or "").strip()

        if raw_rows_json_text:
            try:
                parsed_visible_rows = json.loads(raw_rows_json_text)
            except (TypeError, ValueError, json.JSONDecodeError):
                parsed_visible_rows = []
        else:
            parsed_visible_rows = []

        if isinstance(parsed_visible_rows, list):
            for raw_row in parsed_visible_rows:
                if not isinstance(raw_row, dict):
                    continue

                field_key = (
                    str(
                        raw_row.get("field_key")
                        or raw_row.get("fieldKey")
                        or raw_row.get("key")
                        or ""
                    )
                    .strip()
                    .lower()
                )

                header_key = (
                    str(
                        raw_row.get("header_key")
                        or raw_row.get("headerKey")
                        or raw_row.get("header")
                        or ""
                    )
                    .strip()
                    .lower()
                )

                if not field_key:
                    continue

                if field_key in seen_visible_fields:
                    continue

                seen_visible_fields.add(field_key)
                clean_visible_fields.append(field_key)
                clean_visible_headers.append(header_key)

        if not clean_visible_fields:
            raw_visible_fields_list = list(visible_fields or [])
            raw_visible_headers_list = list(visible_headers or [])

            for row_index, raw_field_key in enumerate(raw_visible_fields_list):
                field_key = str(raw_field_key or "").strip().lower()

                if not field_key:
                    continue

                if field_key in seen_visible_fields:
                    continue

                raw_header_key = (
                    raw_visible_headers_list[row_index]
                    if row_index < len(raw_visible_headers_list)
                    else ""
                )
                header_key = str(raw_header_key or "").strip().lower()

                seen_visible_fields.add(field_key)
                clean_visible_fields.append(field_key)
                clean_visible_headers.append(header_key)
        # APPGENESIS_PROCESS_FIELDS_HEADER_ROWS_JSON_V4_END

        ok, error_message = update_sidebar_menu_process_fields(
            session=session,
            menu_key=clean_menu_key,
            visible_fields=clean_visible_fields,
            visible_headers=clean_visible_headers,
        )

        if not ok:
            if is_ajax_save:
                return JSONResponse(
                    {"ok": False, "error": error_message or "Não foi possível atualizar a configuração dos campos."},
                    status_code=422,
                )
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message
                    or "Não foi possível atualizar a configuração dos campos.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-config",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        success_redirect_url = _build_settings_editor_stay_redirect_url_v1(
            success_message="Configuração dos campos atualizada com sucesso.",
            redirect_menu=redirect_menu,
            settings_edit_key=clean_menu_key,
            settings_tab="campos-config",
            return_url=return_url,
        )

        if is_ajax_save:
            return JSONResponse({"ok": True, "redirect_url": success_redirect_url})

        return RedirectResponse(
            url=success_redirect_url,
            status_code=status.HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/process-field-layout", response_class=HTMLResponse, response_model=None)
def edit_sidebar_menu_process_field_layout_handler(
    request: Request,
    menu_key: str = Form(...),
    field_key: str = Form(...),
    full_width: str = Form(""),
    line_alone: str = Form(""),
    state_after: str = Form(""),
    keep_order: str = Form(""),
    auto_fill: str = Form(""),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )

        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para configurar campos do processo.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-config",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        ok, error_message = update_sidebar_menu_additional_field_layout_v1(
            session=session,
            menu_key=clean_menu_key,
            field_key=field_key,
            layout={
                "full_width": full_width == "1",
                "line_alone": line_alone == "1",
                "state_after": state_after == "1",
                "keep_order": keep_order == "1",
                "auto_fill": auto_fill,
            },
        )

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message or "Não foi possível atualizar o layout do campo.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-config",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Layout do campo atualizado com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-config",
                return_url=return_url,
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/session", response_class=HTMLResponse, response_model=None)
def edit_sidebar_menu_session_handler(
    request: Request,
    menu_key: str = Form(...),
    section_key: str = Form(""),
    menu_label: str = Form(""),
    menu_icon: str = Form(""),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )

        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Apenas Owner pode alterar a sessão do menu.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="sessao",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        if menu_label.strip():
            ok, error_message = update_sidebar_menu_label(
                session, clean_menu_key, menu_label
            )
        else:
            ok, error_message = False, "Nome do menu é obrigatório."

        if ok:
            ok, error_message = update_sidebar_menu_session_v1(
                session=session,
                menu_key=clean_menu_key,
                section_key=section_key,
            )

        if ok:
            ok, error_message = update_sidebar_menu_icon_v1(
                session=session,
                menu_key=clean_menu_key,
                icon_key=menu_icon,
            )

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message or "Não foi possível atualizar a sessão do menu.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="sessao",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Sessão do menu atualizada com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="sessao",
                return_url=return_url,
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )
