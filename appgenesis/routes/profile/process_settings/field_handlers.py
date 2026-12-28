import json

from fastapi import Request, Form, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from appgenesis.services.transport_requests import track_config_transport_v1
from appgenesis.routes.profile.router import router

from appgenesis.menu_settings import (
    resolve_menu_key_alias,
    update_sidebar_menu_label,
    update_sidebar_menu_process_fields,
)
from appgenesis.services.process_settings.additional_field_service import (
    update_sidebar_menu_additional_field_layout_v1,
)
from appgenesis.admin_subprocesses.registry import list_admin_subprocess_configs
from appgenesis.admin_subprocesses.rotulos import parse_rotulos_form_v1, save_rotulos_v1
from appgenesis.services.dados_organizativos import parse_dados_empresa_config_form_v1, save_dados_empresa_config_v1
from appgenesis.services.process_settings.field_service import (
    update_sidebar_menu_icon_v1,
    update_sidebar_menu_session_v1,
)
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.access_filter import MENU_SESSOES_KEY_V1, can_act_on_menu_v1

from appgenesis.db.session import SessionLocal
from appgenesis.routes.profile.process_settings.common import (
    open_settings_session_v1,
    purge_hidden_data_after_save_v1,
    _build_settings_redirect_url,
    _build_settings_editor_stay_redirect_url_v1,
)

@router.post("/settings/menu/process-fields", response_class=HTMLResponse, response_model=None)
@purge_hidden_data_after_save_v1
@track_config_transport_v1
def edit_sidebar_menu_process_fields_handler(
    request: Request,
    menu_key: str = Form(...),
    visible_fields: list[str] = Form(default=[]),
    visible_headers: list[str] = Form(default=[]),
    visible_rows_json: str = Form(""),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
    layout_field_key: str = Form(""),
    layout_occupation: str = Form(""),
    layout_row_size: str = Form(""),
    layout_allow_negative: str = Form(""),
    layout_use_entity_calendar: str = Form(""),
    layout_state_after: str = Form(""),
    layout_keep_order: str = Form(""),
    layout_auto_fill: str = Form(""),
    layout_list_badge_rules: str | None = Form(None),
    layout_field_group: str | None = Form(None),
    layout_message_purpose: str | None = Form(None),
    layout_list_column: str | None = Form(None),
    layout_multiply_group_fields: list[str] = Form(default=[]),
    layout_multiply_quantity_field: str | None = Form(None),
    layout_multiply_read_only: str | None = Form(None),
    layout_multiply_readonly_fields: list[str] = Form(default=[]),
    layout_multiply_unique_fields: list[str] = Form(default=[]),
) -> RedirectResponse | JSONResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)
    # Gravacao AJAX (JS): responde JSON, sem redirect nem recarregamento da pagina.
    is_ajax_save = request.headers.get("x-requested-with") == "appgenesis-ajax-save"

    with open_settings_session_v1(SessionLocal) as session:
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

        # Layout do campo selecionado no editor (mesmo Guardar).
        clean_layout_field_key = str(layout_field_key or "").strip().lower()
        if ok and clean_layout_field_key:
            ok, error_message = update_sidebar_menu_additional_field_layout_v1(
                session=session,
                menu_key=clean_menu_key,
                field_key=clean_layout_field_key,
                layout={
                    "occupation": layout_occupation,
                    "row_size": layout_row_size,
                    "keep_order": layout_keep_order == "1",
                    "allow_negative": layout_allow_negative == "1",
                    "use_entity_calendar": layout_use_entity_calendar == "1",
                    "auto_fill": layout_auto_fill,
                    **(
                        {"list_badge_rules": layout_list_badge_rules}
                        if isinstance(layout_list_badge_rules, str)
                        else {}
                    ),
                    "multiply_group_fields": layout_multiply_group_fields,
                    **(
                        {"multiply_quantity_field": layout_multiply_quantity_field}
                        if isinstance(layout_multiply_quantity_field, str)
                        else {}
                    ),
                    "multiply_readonly_fields": layout_multiply_readonly_fields,
                    "multiply_unique_fields": layout_multiply_unique_fields,
                    **(
                        {"multiply_read_only": layout_multiply_read_only == "1"}
                        if isinstance(layout_multiply_read_only, str)
                        else {}
                    ),
                    **({"message_purpose": layout_message_purpose} if isinstance(layout_message_purpose, str) else {}),
                    # Sem o campo no pedido (editor antigo) preserva o grupo gravado.
                    **({"field_group": layout_field_group} if isinstance(layout_field_group, str) else {}),
                    **({"list_column": layout_list_column == "1"} if isinstance(layout_list_column, str) else {}),
                },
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


@router.post("/settings/menu/session", response_class=HTMLResponse, response_model=None)
@track_config_transport_v1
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

    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )

        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para alterar a sessão do menu.",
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


@router.post("/settings/menu/dados-empresa-config", response_class=HTMLResponse, response_model=None)
@track_config_transport_v1
async def edit_dados_empresa_config_handler(request: Request) -> RedirectResponse:
    # Configuracao da aba Dados da empresa (grupos, dias, calendario) do menu administrativo da entidade.
    form = await request.form()
    redirect_menu = str(form.get("redirect_menu") or "administrativo")
    redirect_target = str(form.get("redirect_target") or "#settings-menu-edit-card")
    return_url = str(form.get("return_url") or "")

    def _save() -> RedirectResponse:
        with open_settings_session_v1(SessionLocal) as session:
            current_user = get_current_user(request, session)
            if current_user is None:
                return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
            entity_id = get_session_entity_id(request)
            if not entity_id or not can_act_on_menu_v1(
                session, user_id=current_user["id"], entity_id=entity_id, menu_key="administrativo", action="editar"
            ):
                error_message = "Sem permissão para alterar Dados da empresa."
            else:
                save_dados_empresa_config_v1(session, entity_id, parse_dados_empresa_config_form_v1(form))
                session.commit()
                error_message = ""
            if error_message:
                return RedirectResponse(
                    url=_build_settings_redirect_url(
                        error_message=error_message,
                        redirect_menu=redirect_menu,
                        redirect_target=redirect_target,
                        settings_edit_key="administrativo",
                        settings_action="edit",
                        settings_tab="campos-config",
                        return_url=return_url,
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )
            return RedirectResponse(
                url=_build_settings_editor_stay_redirect_url_v1(
                    success_message="Dados da empresa atualizados com sucesso.",
                    redirect_menu=redirect_menu,
                    settings_edit_key="administrativo",
                    settings_tab="campos-config",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

    return await run_in_threadpool(_save)


@router.post("/settings/menu/rotulos-subprocessos-config", response_class=HTMLResponse, response_model=None)
@track_config_transport_v1
async def edit_rotulos_subprocessos_config_handler(request: Request) -> RedirectResponse:
    # Rotulos dos subprocessos administrativos da entidade.
    form = await request.form()
    redirect_menu = str(form.get("redirect_menu") or "administrativo")
    redirect_target = str(form.get("redirect_target") or "#settings-menu-edit-card")
    return_url = str(form.get("return_url") or "")

    def _save() -> RedirectResponse:
        with open_settings_session_v1(SessionLocal) as session:
            current_user = get_current_user(request, session)
            if current_user is None:
                return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
            entity_id = get_session_entity_id(request)
            if not entity_id or not can_act_on_menu_v1(
                session, user_id=current_user["id"], entity_id=entity_id, menu_key="administrativo", action="editar"
            ):
                error_message = "Sem permissão para alterar os rótulos."
            else:
                save_rotulos_v1(session, entity_id, parse_rotulos_form_v1(form, list_admin_subprocess_configs()))
                session.commit()
                error_message = ""
            if error_message:
                return RedirectResponse(
                    url=_build_settings_redirect_url(
                        error_message=error_message,
                        redirect_menu=redirect_menu,
                        redirect_target=redirect_target,
                        settings_edit_key="administrativo",
                        settings_action="edit",
                        settings_tab="campos-config",
                        return_url=return_url,
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )
            return RedirectResponse(
                url=_build_settings_editor_stay_redirect_url_v1(
                    success_message="Rótulos atualizados com sucesso.",
                    redirect_menu=redirect_menu,
                    settings_edit_key="administrativo",
                    settings_tab="campos-config",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

    return await run_in_threadpool(_save)
