# ###################################################################################
# (1) ATUALIZACAO DOS CAMPOS ADICIONAIS DO PROCESSO MENU - V1
# ###################################################################################

import json
from typing import Annotated

from fastapi import Request, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import text
from appgenesis.services.transport_requests import track_config_transport_v1
from appgenesis.services.process_settings.normalizers import menu_row_entity_id_v1
from starlette.status import HTTP_302_FOUND, HTTP_303_SEE_OTHER

from appgenesis.routes.profile.router import router
from appgenesis.db.session import SessionLocal
from appgenesis.routes.profile.process_settings.common import (
    protect_default_menu_v1,
    open_settings_session_v1,
    purge_hidden_data_after_save_v1,
    _build_settings_redirect_url,
    _build_settings_editor_stay_redirect_url_v1,
)
from appgenesis.menu_settings import (
    move_sidebar_menu_additional_field,
    resolve_menu_key_alias,
    update_sidebar_menu_additional_fields_v1,
)
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.access_filter import MENU_SESSOES_KEY_V1, can_act_on_menu_v1


# ###################################################################################
# (2) MOVER CAMPO ADICIONAL NO FORMULÁRIO - V1
# ###################################################################################


@router.post("/settings/menu/field-move", response_class=HTMLResponse)
@protect_default_menu_v1("campos-adicionais", fields=True)
@track_config_transport_v1
def move_sidebar_menu_additional_field_handler(
    request: Request,
    menu_key: str = Form(...),
    field_key: str = Form(...),
    direction: str = Form(...),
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
                    error_message="Apenas administradores podem mover campos.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-adicionais",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )


        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para mover campos.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-adicionais",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        ok, error_message = move_sidebar_menu_additional_field(
            session,
            clean_menu_key,
            field_key,
            direction,
        )

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message or "Não foi possível mover o campo.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-adicionais",
                    return_url=return_url,
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_redirect_url(
                success_message="Campo movido com sucesso.",
                redirect_menu=redirect_menu,
                redirect_target=redirect_target,
                settings_edit_key=clean_menu_key,
                settings_action="edit",
                settings_tab="campos-adicionais",
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )


# APPGENESIS_PRESERVE_HEADER_ASSIGNMENTS_V1_START

# ###################################################################################
# (PRESERVE_HEADER_ASSIGNMENTS_V1) PRESERVAR ATRIBUICAO CAMPO -> CABECALHO
# ###################################################################################


def _normalize_menu_key_local_v1(value: object) -> str:
    return str(value or "").strip().lower()


def _read_sidebar_menu_config_v1(session, menu_key: str) -> dict:
    clean_menu_key = _normalize_menu_key_local_v1(menu_key)

    raw_config = session.execute(
        text(
            """
            SELECT menu_config
            FROM sidebar_menu_settings
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            LIMIT 1
            """
        ),
        {"menu_key": clean_menu_key, "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key)},
    ).scalar_one_or_none()

    if not raw_config:
        return {}

    try:
        parsed_config = json.loads(raw_config)
    except (TypeError, ValueError):
        return {}

    return parsed_config if isinstance(parsed_config, dict) else {}


def _write_sidebar_menu_config_v1(session, menu_key: str, menu_config: dict) -> None:
    clean_menu_key = _normalize_menu_key_local_v1(menu_key)

    session.execute(
        text(
            """
            UPDATE sidebar_menu_settings
            SET menu_config = :menu_config
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            """
        ),
        {
            "menu_key": clean_menu_key,
            "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key),
            "menu_config": json.dumps(menu_config, ensure_ascii=False),
        },
    )


def _get_header_assignments_from_config_v1(menu_config: dict) -> dict[str, str]:
    assignments: dict[str, str] = {}

    raw_rows = menu_config.get("process_visible_field_rows")
    if isinstance(raw_rows, list):
        for raw_row in raw_rows:
            if not isinstance(raw_row, dict):
                continue

            field_key = _normalize_menu_key_local_v1(raw_row.get("field_key"))
            header_key = _normalize_menu_key_local_v1(raw_row.get("header_key"))

            if not field_key or not header_key:
                continue

            assignments[field_key] = header_key

    raw_header_map = menu_config.get("process_visible_field_header_map")
    if isinstance(raw_header_map, dict):
        for raw_field_key, raw_header_key in raw_header_map.items():
            field_key = _normalize_menu_key_local_v1(raw_field_key)
            header_key = _normalize_menu_key_local_v1(raw_header_key)

            if not field_key or not header_key:
                continue

            assignments[field_key] = header_key

    return assignments


def _get_header_keys_from_config_v1(menu_config: dict) -> set[str]:
    header_keys: set[str] = set()

    raw_fields = menu_config.get("additional_fields")
    if not isinstance(raw_fields, list):
        return header_keys

    for raw_field in raw_fields:
        if not isinstance(raw_field, dict):
            continue

        field_key = _normalize_menu_key_local_v1(raw_field.get("key"))
        field_type = _normalize_menu_key_local_v1(
            raw_field.get("field_type") or raw_field.get("type")
        )

        if field_key and field_type == "header":
            header_keys.add(field_key)

    return header_keys


def _get_visible_fields_from_config_v1(menu_config: dict) -> list[str]:
    visible_fields: list[str] = []
    seen_fields: set[str] = set()

    raw_visible_fields = menu_config.get("process_visible_fields")
    if isinstance(raw_visible_fields, list):
        for raw_field_key in raw_visible_fields:
            field_key = _normalize_menu_key_local_v1(raw_field_key)

            if not field_key or field_key in seen_fields:
                continue

            seen_fields.add(field_key)
            visible_fields.append(field_key)

    raw_rows = menu_config.get("process_visible_field_rows")
    if isinstance(raw_rows, list):
        for raw_row in raw_rows:
            if not isinstance(raw_row, dict):
                continue

            field_key = _normalize_menu_key_local_v1(raw_row.get("field_key"))

            if not field_key or field_key in seen_fields:
                continue

            seen_fields.add(field_key)
            visible_fields.append(field_key)

    return visible_fields


def _restore_menu_header_assignments_after_additional_fields_v1(
    session,
    menu_key: str,
    old_menu_config: dict,
) -> None:
    old_assignments = _get_header_assignments_from_config_v1(old_menu_config)

    if not old_assignments:
        return

    current_config = _read_sidebar_menu_config_v1(session, menu_key)
    if not current_config:
        return

    current_header_keys = _get_header_keys_from_config_v1(current_config)
    current_visible_fields = _get_visible_fields_from_config_v1(current_config)
    current_assignments = {
        _normalize_menu_key_local_v1(field_key): _normalize_menu_key_local_v1(header_key)
        for field_key, header_key in (current_config.get("process_visible_field_header_map") or {}).items()
        if _normalize_menu_key_local_v1(field_key) and _normalize_menu_key_local_v1(header_key)
    }
    explicitly_automatic_fields = {
        _normalize_menu_key_local_v1(field.get("key"))
        for field in (current_config.get("additional_fields") or [])
        if isinstance(field, dict)
        and _normalize_menu_key_local_v1(field.get("header_key")) == "__auto__"
    }

    if not current_visible_fields:
        return

    restored_header_map: dict[str, str] = {}
    restored_rows: list[dict[str, str]] = []

    for field_key in current_visible_fields:
        if field_key in current_header_keys:
            continue

        header_key = current_assignments.get(field_key)
        if header_key is None and field_key not in explicitly_automatic_fields:
            header_key = old_assignments.get(field_key, "")
        header_key = header_key or ""
        if header_key not in current_header_keys:
            header_key = ""

        if header_key:
            restored_header_map[field_key] = header_key

        restored_rows.append(
            {
                "field_key": field_key,
                "header_key": header_key,
            }
        )

    # Keep the legacy mirrors aligned with the restored modern mapping so older
    # consumers do not resurrect stale header assignments on the next load.
    legacy_visible_fields: list[str] = []
    emitted_legacy_keys: set[str] = set()
    active_header_key = ""

    for restored_row in restored_rows:
        field_key = _normalize_menu_key_local_v1(restored_row.get("field_key"))
        header_key = _normalize_menu_key_local_v1(restored_row.get("header_key"))

        if header_key and header_key != active_header_key:
            if header_key not in emitted_legacy_keys:
                legacy_visible_fields.append(header_key)
                emitted_legacy_keys.add(header_key)
            active_header_key = header_key

        if not header_key:
            active_header_key = ""

        if not field_key or field_key in emitted_legacy_keys:
            continue

        legacy_visible_fields.append(field_key)
        emitted_legacy_keys.add(field_key)

    current_config["process_visible_fields"] = [
        str(row.get("field_key") or "").strip().lower()
        for row in restored_rows
        if str(row.get("field_key") or "").strip()
    ]
    current_config["process_visible_headers"] = list(
        dict.fromkeys(
            [
                str(row.get("header_key") or "").strip().lower()
                for row in restored_rows
                if str(row.get("header_key") or "").strip()
            ]
        )
    )
    current_config["process_visible_field_header_map"] = restored_header_map
    current_config["process_visible_field_rows"] = restored_rows
    current_config["visible_fields"] = legacy_visible_fields
    current_config["visible_field_headers"] = restored_header_map

    _write_sidebar_menu_config_v1(session, menu_key, current_config)
    session.commit()


def _update_sidebar_menu_additional_fields_preserve_headers_v1(
    session,
    menu_key: str,
    payload_fields: list[dict[str, str]],
) -> tuple[bool, str]:
    old_menu_config = _read_sidebar_menu_config_v1(session, menu_key)

    ok, error_message = update_sidebar_menu_additional_fields_v1(
        session,
        menu_key,
        payload_fields,
    )

    if not ok:
        return ok, error_message

    _restore_menu_header_assignments_after_additional_fields_v1(
        session,
        menu_key,
        old_menu_config,
    )

    return ok, error_message


# APPGENESIS_PRESERVE_HEADER_ASSIGNMENTS_V1_END


@router.post("/settings/menu/process-additional-fields", response_class=HTMLResponse)
@protect_default_menu_v1("campos-adicionais", fields=True)
@purge_hidden_data_after_save_v1
@track_config_transport_v1
def edit_sidebar_menu_process_additional_fields_v1(
    request: Request,
    menu_key: str = Form(...),
    additional_field_key: list[str] = Form(default=[]),
    additional_field_label: list[str] = Form(default=[]),
    additional_field_type: list[str] = Form(default=[]),
        additional_field_header_key: Annotated[list[str] | None, Form()] = None,
    additional_field_button_style: list[str] = Form(default=[]),
    additional_field_required: list[str] = Form(default=[]),
    additional_field_size: list[str] = Form(default=[]),
    additional_field_list_key: list[str] = Form(default=[]),
    additional_field_list_source_type: list[str] = Form(default=[]),
    additional_field_manual_list_key: list[str] = Form(default=[]),
    additional_field_manual_list_items: list[str] = Form(default=[]),
    additional_field_automatic_source_process_key: list[str] = Form(default=[]),
    additional_field_automatic_source_section_key: list[str] = Form(default=[]),
    additional_field_automatic_source_field_key: list[str] = Form(default=[]),
    additional_field_automatic_only_active: list[str] = Form(default=[]),
    additional_field_is_process_condition: Annotated[list[str] | None, Form()] = None,
    additional_field_condition_mode: Annotated[list[str] | None, Form()] = None,
    additional_field_condition_target_key: Annotated[list[str] | None, Form()] = None,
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
                    error_message="Sem permissão para alterar definições do menu.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-adicionais",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )


        if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message="Sem permissão para configurar campos adicionais por processo.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-adicionais",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        additional_field_header_key_values = additional_field_header_key or []
        rows_count = max(
            len(additional_field_key),
            len(additional_field_label),
            len(additional_field_type),
            len(additional_field_header_key_values),
            len(additional_field_button_style),
            len(additional_field_required),
            len(additional_field_size),
            len(additional_field_list_key),
            len(additional_field_list_source_type),
            len(additional_field_manual_list_key),
            len(additional_field_manual_list_items),
            len(additional_field_automatic_source_process_key),
            len(additional_field_automatic_source_section_key),
            len(additional_field_automatic_source_field_key),
            len(additional_field_automatic_only_active),
            len(additional_field_is_process_condition or []),
            len(additional_field_condition_mode or []),
            len(additional_field_condition_target_key or []),
        )

        payload_fields: list[dict] = []

        for row_index in range(rows_count):
            payload_fields.append(
                {
                    "key": additional_field_key[row_index]
                    if row_index < len(additional_field_key)
                    else "",
                    "label": additional_field_label[row_index]
                    if row_index < len(additional_field_label)
                    else "",
                    "field_type": additional_field_type[row_index]
                    if row_index < len(additional_field_type)
                    else "",
                    "header_key": additional_field_header_key_values[row_index]
                    if row_index < len(additional_field_header_key_values)
                    else "",
                    "button_style": additional_field_button_style[row_index]
                    if row_index < len(additional_field_button_style)
                    else "",
                    "is_required": additional_field_required[row_index]
                    if row_index < len(additional_field_required)
                    else "",
                    "size": additional_field_size[row_index]
                    if row_index < len(additional_field_size)
                    else "",
                    "list_key": additional_field_list_key[row_index]
                    if row_index < len(additional_field_list_key)
                    else "",
                    "list_source_type": additional_field_list_source_type[row_index]
                    if row_index < len(additional_field_list_source_type)
                    else "",
                    "manual_list_key": additional_field_manual_list_key[row_index]
                    if row_index < len(additional_field_manual_list_key)
                    else "",
                    "manual_list_items": additional_field_manual_list_items[row_index]
                    if row_index < len(additional_field_manual_list_items)
                    else "",
                    "automatic_source_process_key": additional_field_automatic_source_process_key[
                        row_index
                    ]
                    if row_index < len(additional_field_automatic_source_process_key)
                    else "",
                    "automatic_source_section_key": additional_field_automatic_source_section_key[
                        row_index
                    ]
                    if row_index < len(additional_field_automatic_source_section_key)
                    else "",
                    "automatic_source_field_key": additional_field_automatic_source_field_key[
                        row_index
                    ]
                    if row_index < len(additional_field_automatic_source_field_key)
                    else "",
                    "automatic_only_active": additional_field_automatic_only_active[
                        row_index
                    ]
                    if row_index < len(additional_field_automatic_only_active)
                    else "",
                    "is_process_condition": (
                        (additional_field_is_process_condition or [])[row_index]
                        if row_index < len(additional_field_is_process_condition or [])
                        else ""
                    )
                    == "1",
                    "condition_mode": (additional_field_condition_mode or [])[row_index]
                    if row_index < len(additional_field_condition_mode or [])
                    else "",
                    "condition_target_key": (additional_field_condition_target_key or [])[row_index]
                    if row_index < len(additional_field_condition_target_key or [])
                    else "",
                }
            )

        ok, error_message = _update_sidebar_menu_additional_fields_preserve_headers_v1(
            session,
            clean_menu_key,
            payload_fields,
        )

        if not ok:
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error_message
                    or "Não foi possível atualizar os campos adicionais do processo.",
                    redirect_menu=redirect_menu,
                    redirect_target=redirect_target,
                    settings_edit_key=clean_menu_key,
                    settings_action="edit",
                    settings_tab="campos-adicionais",
                    return_url=return_url,
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        return RedirectResponse(
            url=_build_settings_editor_stay_redirect_url_v1(
                success_message="Campos adicionais e hierarquia do processo atualizados com sucesso.",
                redirect_menu=redirect_menu,
                settings_edit_key=clean_menu_key,
                settings_tab="campos-adicionais",
                return_url=return_url,
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )
