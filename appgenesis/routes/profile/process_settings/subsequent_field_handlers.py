from fastapi import Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.status import HTTP_302_FOUND, HTTP_303_SEE_OTHER

from appgenesis.services.transport_requests import track_config_transport_v1
from appgenesis.routes.profile.router import router

from appgenesis.menu_settings import (
    resolve_menu_key_alias,
    update_sidebar_menu_subsequent_fields,
)
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.pending_records import update_sidebar_menu_pending_rule_v1
from appgenesis.services.leader_home import update_leader_blocks_v1
from appgenesis.services.list_actions import update_sidebar_menu_list_actions_v1
from appgenesis.services.mobile_settings import update_mobile_app_settings_v1
from appgenesis.services.query_tabs import update_sidebar_menu_query_tab_v1
from appgenesis.services.expiry_records import update_sidebar_menu_expiry_field_v1
from appgenesis.services.unique_records import update_sidebar_menu_unique_fields_v1
from appgenesis.services.access_filter import MENU_SESSOES_KEY_V1, can_act_on_menu_v1

from appgenesis.db.session import SessionLocal
from appgenesis.routes.profile.process_settings.common import (
    open_settings_session_v1,
    purge_hidden_data_after_save_v1,
    _build_settings_redirect_url,
    _build_settings_editor_stay_redirect_url_v1,
)


@router.post("/settings/menu/process-subsequent-fields", response_class=HTMLResponse)
@purge_hidden_data_after_save_v1
@track_config_transport_v1
def edit_sidebar_menu_process_subsequent_fields_handler(
    request: Request,
    menu_key: str = Form(...),
    subsequent_field_key: list[str] = Form(default=[]),
    subsequent_trigger_field: list[str] = Form(default=[]),
    subsequent_field: list[str] = Form(default=[]),
    subsequent_operator: list[str] = Form(default=[]),
    subsequent_trigger_value: list[str] = Form(default=[]),
    subsequent_target_type: list[str] = Form(default=[]),
    subsequent_effect: list[str] = Form(default=[]),
    subsequent_show_lock: list[str] = Form(default=[]),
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
                status_code=HTTP_302_FOUND,
            )

        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para alterar campos subsequentes.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )


        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para configurar campos subsequentes.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        rows_count = max(
            len(subsequent_field_key),
            len(subsequent_trigger_field),
            len(subsequent_field),
            len(subsequent_operator),
            len(subsequent_trigger_value),
            len(subsequent_target_type),
        )

        payload_fields: list[dict[str, str]] = []

        for row_index in range(rows_count):
            if row_index < len(subsequent_trigger_field) and row_index < len(
                subsequent_field
            ):
                payload_fields.append(
                    {
                        "key": subsequent_field_key[row_index]
                        if row_index < len(subsequent_field_key)
                        else "",
                        "trigger_field": subsequent_trigger_field[row_index]
                        if row_index < len(subsequent_trigger_field)
                        else "",
                        "field_key": subsequent_field[row_index]
                        if row_index < len(subsequent_field)
                        else "",
                        "operator": subsequent_operator[row_index]
                        if row_index < len(subsequent_operator)
                        else "",
                        "trigger_value": subsequent_trigger_value[row_index]
                        if row_index < len(subsequent_trigger_value)
                        else "",
                        "target_type": subsequent_target_type[row_index]
                        if row_index < len(subsequent_target_type)
                        else "field",
                        "effect": subsequent_effect[row_index]
                        if row_index < len(subsequent_effect)
                        else "show",
                        "show_lock": subsequent_show_lock[row_index]
                        if row_index < len(subsequent_show_lock)
                        else "",
                    }
                )

        ok, error_message = update_sidebar_menu_subsequent_fields(
            session,
            clean_menu_key,
            payload_fields,
        )

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message
                    or "Não foi possível atualizar os campos subsequentes.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Campos subsequentes atualizados com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-subsequentes",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/pending-rule", response_class=HTMLResponse)
@track_config_transport_v1
def edit_sidebar_menu_pending_rule_handler(
    request: Request,
    menu_key: str = Form(...),
    field_key: str = Form(""),
    value: str = Form(""),
    done_field_key: str = Form(""),
    done_value: str = Form(""),
    initial_value: str = Form(""),
    title: str = Form(""),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=HTTP_302_FOUND)

        if can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            ok, error_message = update_sidebar_menu_pending_rule_v1(
                session,
                clean_menu_key,
                {"field_key": field_key, "value": value, "done_field_key": done_field_key, "done_value": done_value, "initial_value": initial_value, "title": title},
            )
        else:
            ok, error_message = False, "Sem permissão para configurar as pendências."

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message,
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Pendências atualizadas com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-subsequentes",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/expiry-field", response_class=HTMLResponse)
@track_config_transport_v1
def edit_sidebar_menu_expiry_field_handler(
    request: Request,
    menu_key: str = Form(...),
    expiry_field_key: str = Form(""),
    delete_active: str = Form(""),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=HTTP_302_FOUND)

        if can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            ok, error_message = update_sidebar_menu_expiry_field_v1(
                session, clean_menu_key, expiry_field_key, delete_active=delete_active == "1"
            )
        else:
            ok, error_message = False, "Sem permissão para configurar os registos vencidos."

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message,
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Regra de registos vencidos atualizada com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-subsequentes",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/unique-fields", response_class=HTMLResponse)
@track_config_transport_v1
def edit_sidebar_menu_unique_fields_handler(
    request: Request,
    menu_key: str = Form(...),
    unique_field_keys: list[str] = Form(default=[]),
    slot_field_keys: list[str] = Form(default=[]),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=HTTP_302_FOUND)

        if can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            ok, error_message = update_sidebar_menu_unique_fields_v1(
                session, clean_menu_key, unique_field_keys, slot_field_keys
            )
        else:
            ok, error_message = False, "Sem permissão para configurar os duplicados."

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message,
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Regra de duplicados atualizada com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-subsequentes",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/query-tab", response_class=HTMLResponse)
@track_config_transport_v1
def edit_sidebar_menu_query_tab_handler(
    request: Request,
    menu_key: str = Form(...),
    tab_key: str = Form(""),
    label: str = Form(""),
    source_section: str = Form(""),
    field_key: str = Form(""),
    value: str = Form(""),
    columns: list[str] = Form(default=[]),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=HTTP_302_FOUND)

        if can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            ok, error_message = update_sidebar_menu_query_tab_v1(
                session,
                clean_menu_key,
                {"key": tab_key, "label": label, "source_section": source_section, "field_key": field_key, "value": value, "columns": columns},
            )
        else:
            ok, error_message = False, "Sem permissão para configurar as abas de consulta."

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message,
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Aba de consulta atualizada com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-subsequentes",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/list-actions", response_class=HTMLResponse)
@track_config_transport_v1
def edit_sidebar_menu_list_actions_handler(
    request: Request,
    menu_key: str = Form(...),
    tab_keys: list[str] = Form(default=[]),
    actions: list[str] = Form(default=[]),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=HTTP_302_FOUND)

        if can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            ok, error_message = update_sidebar_menu_list_actions_v1(session, clean_menu_key, tab_keys, actions)
        else:
            ok, error_message = False, "Sem permissão para configurar as ações da lista."

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message,
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos_subsequentes",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Ações da lista atualizadas com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-subsequentes",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


# Sem track_config_transport_v1: a configuração do aplicativo (atalhos, ordem, visibilidade) não é do site
# e não exige request de transporte. Ver docs/specs/transportes-configuracao.md.
@router.post("/settings/menu/mobile-app", response_class=HTMLResponse)
def edit_sidebar_menu_mobile_app_handler(
    request: Request,
    menu_key: str = Form(...),
    mobile_enabled: str = Form(""),
    mobile_shortcut: str = Form(""),
    mobile_order: str = Form(""),
    mobile_view: str = Form("lista"),
    mobile_list_configured: str = Form(""),
    mobile_list_fields: list[str] = Form(default=[]),
    mobile_support_notice: str = Form(""),
    mobile_support_recipients: list[str] = Form(default=[]),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=HTTP_302_FOUND)

        entity_id = get_session_entity_id(request)
        if can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=entity_id, menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            ok, error_message = update_mobile_app_settings_v1(
                session,
                clean_menu_key,
                entity_id=entity_id,
                enabled=mobile_enabled == "1",
                shortcut=mobile_shortcut == "1",
                order=mobile_order,
                view=mobile_view,
                list_fields=mobile_list_fields if mobile_list_configured == "1" else None,
                support_notice_enabled=mobile_support_notice == "1",
                support_recipients=mobile_support_recipients,
            )
        else:
            ok, error_message = False, "Sem permissão para configurar o aplicativo."

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message,
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="geral",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Aplicativo atualizado com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="geral",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


@router.post("/settings/menu/leader-blocks", response_class=HTMLResponse)
@track_config_transport_v1
def edit_sidebar_menu_leader_blocks_handler(
    request: Request,
    menu_key: str = Form("home"),
    block_key: list[str] = Form([]),
    block_title: list[str] = Form([]),
    block_order: list[str] = Form([]),
    block_enabled: list[str] = Form([]),
    redirect_menu: str = Form("administrativo"),
    redirect_target: str = Form("#settings-menu-edit-card"),
    return_url: str = Form(""),
) -> RedirectResponse:
    with open_settings_session_v1(SessionLocal) as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=HTTP_302_FOUND)

        if can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            rows = [
                {"key": key, "title": title, "order": order, "enabled": key in block_enabled}
                for key, title, order in zip(block_key, block_title, block_order)
            ]
            ok, error_message = update_leader_blocks_v1(session, rows)
        else:
            ok, error_message = False, "Sem permissão para configurar os blocos do Home."

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message,
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key="home",
                    settings_action="edit",
                    settings_tab="geral",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Blocos do líder atualizados com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key="home",
                settings_tab="geral",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )
