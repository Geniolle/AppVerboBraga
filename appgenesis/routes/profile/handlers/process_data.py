from __future__ import annotations

from datetime import (
    date,
    datetime,
    timezone,
)
from typing import Any
from uuid import uuid4
from fastapi import (
    Request,
    status,
)
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from appgenesis.services.process_settings.multiply_link import (
    find_duplicate_unique_row_v1,
    multiply_unique_duplicate_message_v1,
)
from appgenesis.db.session import SessionLocal
from appgenesis.services.process_records_service import uses_entity_records_v1
from appgenesis.services.entity_scoped_sync import get_or_create_profile_entity_member
from appgenesis.menu_settings import (
    get_sidebar_menu_settings,
    resolve_menu_key_alias,
)
from appgenesis.services.session import (
    get_current_user,
    get_session_entity_id,
)
from appgenesis.services.process_settings.hidden_data_purge import purge_hidden_process_data
from appgenesis.services.process_field_rules import (
    _normalize_process_field_required,
    _normalize_process_field_size,
    _normalize_process_field_type,
    _parse_process_date_value,
    _submitted_process_field_value_v1,
)
from appgenesis.services.process_record_save import (
    SaveResult,
    _logged_entity_number_v1,
    prepare_process_save_v1,
    required_action_v1,
    save_process_record_v1,
)
from appgenesis.services.profile import (
    build_menu_process_field_storage_key,
    build_menu_process_records_storage_key,
    build_menu_process_quantity_storage_key,
    filter_process_fields_by_hidden_targets,
    get_hidden_process_targets_from_rules,
    get_readonly_process_targets_from_rules,
    read_entity_profile_fields,
    parse_menu_process_records,
    write_entity_profile_fields,
    serialize_menu_process_records,
    parse_menu_process_quantity_values,
    serialize_menu_process_quantity_values,
)
from appgenesis.models import (
    Member,
    User,
)
from appgenesis.routes.profile.router import router
from appgenesis.routes.profile.handlers.profile_common import (
    _build_post_save_redirect_url_v6,
    _is_absence_process,
    _menu_action_denied_v1,
    _normalize_lookup_text,
    _normalize_process_state,
)


def _is_start_date_field(field_key: str, field_label: str) -> bool:
    joined = f"{_normalize_lookup_text(field_key)} {_normalize_lookup_text(field_label)}".strip()
    if not joined:
        return False
    return ("data inicio" in joined) or (" inicio" in joined) or joined.endswith("inicio")

def _is_end_date_field(field_key: str, field_label: str) -> bool:
    joined = f"{_normalize_lookup_text(field_key)} {_normalize_lookup_text(field_label)}".strip()
    if not joined:
        return False
    return ("data fim" in joined) or (" fim" in joined) or joined.endswith("fim")


def _save_result_redirect_v1(submitted_form: Any, menu_key: str, result: SaveResult) -> RedirectResponse:
    message = {"profile_success" if result.ok else "profile_error": result.message}
    return RedirectResponse(
        url=_build_post_save_redirect_url_v6(submitted_form, menu=menu_key, **message),
        status_code=status.HTTP_303_SEE_OTHER,
    )


def _save_entity_process_record(*, submitted_form: Any, menu_key: str, **context: Any) -> RedirectResponse:
    """Registo partilhado por entidade: as regras estao em services/process_record_save.py."""
    result = save_process_record_v1(submitted=submitted_form, menu_key=menu_key, **context)
    return _save_result_redirect_v1(submitted_form, menu_key, result)


@router.post("/users/profile/process-data")
async def update_dynamic_process_profile(request: Request) -> RedirectResponse:
    submitted_form = await request.form()
    clean_menu_key = resolve_menu_key_alias(submitted_form.get("menu_key"))
    requested_section_key = str(submitted_form.get("section_key") or "").strip()
    requested_history_action = str(submitted_form.get("history_action") or "").strip().lower()
    requested_history_record_id = str(submitted_form.get("history_record_id") or "").strip()
    requested_history_record_state = str(
        submitted_form.get("history_record_state") or ""
    ).strip().lower()
    if clean_menu_key and _menu_action_denied_v1(request, clean_menu_key, (required_action_v1(requested_history_action),)):
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key, profile_error="Sem permissão para esta ação neste processo."),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if not clean_menu_key:
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, menu="home",
                profile_error="Processo inválido.",
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )

        member = session.execute(
            select(Member).join(User, User.member_id == Member.id).where(User.id == current_user["id"])
        ).scalar_one_or_none()
        if member is None:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Membro associado ao utilizador não encontrado.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        sidebar_menu_settings = get_sidebar_menu_settings(
            session,
            active_entity_id=get_session_entity_id(request),
        )
        process_setting = next(
            (
                row
                for row in sidebar_menu_settings
                if str(row.get("key") or "").strip().lower() == clean_menu_key
            ),
            None,
        )
        if process_setting is None:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu="home",
                    profile_error="Processo não encontrado.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        section_context = prepare_process_save_v1(
            session,
            process_setting=process_setting,
            menu_key=clean_menu_key,
            section_key=requested_section_key,
            view_section_key=str(submitted_form.get("view_section_key") or "").strip(),
            history_action=requested_history_action,
            entity_id=get_session_entity_id(request),
            user_id=current_user["id"],
        )
        if isinstance(section_context, SaveResult):
            return _save_result_redirect_v1(submitted_form, clean_menu_key, section_context)
        process_setting = section_context.process_setting
        requested_history_action = section_context.history_action
        quantity_rules = section_context.quantity_rules
        section_field_keys_for_rules = section_context.section_field_keys_for_rules
        section_field_keys = section_context.section_field_keys
        absence_process_mode = _is_absence_process(clean_menu_key, process_setting)
        history_process_mode = bool(section_context.layout.get("uses_record_history"))
        record_label_singular = str(section_context.layout.get("singular_label") or "registo").strip() or "registo"
        record_state_enabled = bool(section_context.layout.get("state_enabled"))

        if uses_entity_records_v1(clean_menu_key, process_setting.get("menu_config")):
            return _save_entity_process_record(
                session=session,
                submitted_form=submitted_form,
                process_setting=process_setting,
                menu_key=clean_menu_key,
                section_key=requested_section_key,
                view_section_key=str(submitted_form.get("view_section_key") or "").strip(),
                section_field_keys=section_field_keys,
                history_action=requested_history_action,
                record_id=requested_history_record_id,
                entity_id=get_session_entity_id(request),
                user_id=current_user["id"],
                menu_settings=sidebar_menu_settings,
            )

        field_meta_by_key: dict[str, dict[str, Any]] = {}
        field_section_map: dict[str, str] = {}
        for raw_row in process_setting.get("process_visible_field_rows") or []:
            if not isinstance(raw_row, dict):
                continue
            field_key = str(raw_row.get("field_key") or "").strip().lower()
            if not field_key:
                continue
            field_section_map[field_key] = str(raw_row.get("header_key") or "").strip().lower()
        for raw_option in process_setting.get("process_field_options") or []:
            option_key = str(raw_option.get("key") or "").strip().lower()
            if not option_key:
                continue
            option_type = _normalize_process_field_type(raw_option.get("field_type"))
            option_size = _normalize_process_field_size(raw_option.get("size"), option_type)
            option_label = str(raw_option.get("label") or option_key).strip() or option_key
            option_required = _normalize_process_field_required(
                raw_option.get("is_required", raw_option.get("required"))
            )
            field_meta_by_key[option_key] = {
                "field_type": option_type,
                "size": option_size,
                "label": option_label,
                "is_required": option_required and option_type != "header",
                "auto_fill": str(raw_option.get("auto_fill") or "").strip().lower(),
            }

        # Fonte unica: dados do utilizador NA entidade da sessao (entity_members), nunca a linha global.
        profile_entity_member = get_or_create_profile_entity_member(
            session, member, get_session_entity_id(request)
        )
        if profile_entity_member is None:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Sem entidade associada ao utilizador.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        existing_profile_fields = read_entity_profile_fields(profile_entity_member)
        records_storage_key = build_menu_process_records_storage_key(clean_menu_key)
        existing_records = (
            parse_menu_process_records(existing_profile_fields.get(records_storage_key))
            if records_storage_key
            else []
        )
        current_process_values_by_field: dict[str, str] = {}
        for option_key in field_meta_by_key.keys():
            storage_key = build_menu_process_field_storage_key(clean_menu_key, option_key)
            if not storage_key:
                continue
            current_process_values_by_field[option_key] = str(existing_profile_fields.get(storage_key) or "").strip()
        for field_key in section_field_keys:
            field_meta = field_meta_by_key.get(field_key) or {}
            field_type = _normalize_process_field_type(field_meta.get("field_type"))
            input_name = f"process_field__{field_key}"
            if field_type == "flag":
                current_process_values_by_field[field_key] = (
                    "1" if str(submitted_form.get(input_name) or "").strip() == "1" else "0"
                )
                continue
            if field_meta.get("auto_fill") == "utilizador_logado":
                # So leitura: o valor e sempre o nome do utilizador logado, nunca o que vem do formulario.
                current_process_values_by_field[field_key] = str(member.full_name or "").strip()
                continue
            if field_meta.get("auto_fill") == "entidade_logada":
                # So leitura: o valor e sempre o Nº da entidade logada, nunca o que vem do formulario.
                current_process_values_by_field[field_key] = _logged_entity_number_v1(session, get_session_entity_id(request))
                continue
            current_process_values_by_field[field_key] = str(submitted_form.get(input_name) or "").strip()

        hidden_process_targets = get_hidden_process_targets_from_rules(
            process_setting.get("process_subsequent_fields"),
            current_process_values_by_field,
        )
        submitted_quantity_values_by_rule: dict[str, list[dict[str, str]]] = {}
        for rule in quantity_rules:
            rule_key = str(rule.get("key") or "").strip().lower()
            header_key = str(rule.get("header_key") or "").strip().lower()
            rule_mode = str(rule.get("mode") or "").strip().lower()
            repeated_field_keys = [
                str(raw_field_key or "").strip().lower()
                for raw_field_key in rule.get("repeated_field_keys", [])
                if str(raw_field_key or "").strip()
            ]
            if not rule_key or not repeated_field_keys:
                continue

            applies_to_current_section = False
            if header_key:
                applies_to_current_section = header_key == str(requested_section_key or "").strip().lower()
            else:
                applies_to_current_section = repeated_field_keys[0] in section_field_keys_for_rules

            if not applies_to_current_section:
                continue
            # Multiplicar de campo oculto por regra: nao grava (igual aos campos ocultos).
            if any(key in hidden_process_targets for key in repeated_field_keys):
                continue

            payload_name = f"process_quantity_payload__{rule_key}"
            raw_payload = str(submitted_form.get(payload_name) or "").strip()
            if not raw_payload:
                submitted_quantity_values_by_rule[rule_key] = []
                continue

            parsed_payload = parse_menu_process_quantity_values(raw_payload)
            if not parsed_payload:
                submitted_quantity_values_by_rule[rule_key] = []
                continue

            # Multiplicar: o numero de blocos e o que o utilizador adicionou (+ e -), limitado a max_items.
            limited_quantity = max(0, min(len(parsed_payload), int(rule.get("max_items") or 1)))
            limited_items = parsed_payload[:limited_quantity]
            normalized_items: list[dict[str, str]] = []

            for raw_item in limited_items:
                clean_item: dict[str, str] = {}
                for repeated_field_key in repeated_field_keys:
                    field_meta = field_meta_by_key.get(repeated_field_key) or {}
                    field_type = _normalize_process_field_type(field_meta.get("field_type"))
                    field_size = _normalize_process_field_size(field_meta.get("size"), field_type)
                    clean_value = str(raw_item.get(repeated_field_key) or "").strip()
                    if field_type == "flag":
                        clean_item[repeated_field_key] = "1" if clean_value == "1" else "0"
                        continue
                    if isinstance(field_size, int) and field_size > 0:
                        clean_value = clean_value[:field_size]
                    if clean_value:
                        clean_item[repeated_field_key] = clean_value
                normalized_items.append(clean_item)

            if rule_mode == "multiply_unique":
                # Opcoes unicas: remove repetidas entre itens (o limite e o numero de opcoes, aplicado no formulario).
                seen_unique: set[str] = set()
                unique_items: list[dict[str, str]] = []
                for clean_item in normalized_items:
                    unique_value = clean_item.get(repeated_field_keys[0], "")
                    if not unique_value or unique_value in seen_unique:
                        continue
                    seen_unique.add(unique_value)
                    unique_items.append(clean_item)
                normalized_items = unique_items

            duplicate_row = find_duplicate_unique_row_v1(normalized_items, rule.get("unique_fields") or [])
            if duplicate_row:
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=multiply_unique_duplicate_message_v1(
                            str(rule.get("label") or rule_key),
                            [str((field_meta_by_key.get(key) or {}).get("label") or key) for key in rule.get("unique_fields") or []],
                            duplicate_row,
                        ),
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )
            submitted_quantity_values_by_rule[rule_key] = normalized_items
        active_section_field_keys = filter_process_fields_by_hidden_targets(
            section_field_keys,
            hidden_process_targets,
            field_section_map,
        )

        if history_process_mode and requested_history_action == "delete":
            if not requested_history_record_id:
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=f"{record_label_singular.capitalize()} inválido para eliminar.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

            filtered_records = [
                row
                for row in existing_records
                if str(row.get("record_id") or "").strip() != requested_history_record_id
            ]
            if len(filtered_records) == len(existing_records):
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=f"{record_label_singular.capitalize()} não encontrado para eliminar.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

            if records_storage_key:
                serialized_records = serialize_menu_process_records(filtered_records)
                if serialized_records:
                    existing_profile_fields[records_storage_key] = serialized_records
                else:
                    existing_profile_fields.pop(records_storage_key, None)
            for field_key in active_section_field_keys:
                storage_key = build_menu_process_field_storage_key(clean_menu_key, field_key)
                if storage_key:
                    existing_profile_fields.pop(storage_key, None)
            for rule in quantity_rules:
                quantity_storage_key = build_menu_process_quantity_storage_key(
                    clean_menu_key,
                    str(rule.get("key") or "").strip().lower(),
                )
                if quantity_storage_key:
                    existing_profile_fields.pop(quantity_storage_key, None)

            write_entity_profile_fields(profile_entity_member, existing_profile_fields)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=f"Falha ao eliminar o {record_label_singular}.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_success=f"{record_label_singular.capitalize()} eliminado com sucesso.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        if history_process_mode and requested_history_action == "toggle_status":
            if not record_state_enabled:
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=f"{record_label_singular.capitalize()} não suporta alteração de estado.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )
            if not requested_history_record_id:
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=f"{record_label_singular.capitalize()} inválido para alterar estado.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

            next_state = _normalize_process_state(requested_history_record_state)
            updated = False
            for row in existing_records:
                if str(row.get("record_id") or "").strip() != requested_history_record_id:
                    continue
                row_values = row.get("values") if isinstance(row.get("values"), dict) else {}
                normalized_row_values = dict(row_values)
                normalized_row_values["__estado"] = next_state
                row["values"] = normalized_row_values
                updated = True
                break

            if not updated:
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=f"{record_label_singular.capitalize()} não encontrado para alterar estado.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

            if records_storage_key:
                serialized_records = serialize_menu_process_records(existing_records[:200])
                if serialized_records:
                    existing_profile_fields[records_storage_key] = serialized_records
                else:
                    existing_profile_fields.pop(records_storage_key, None)

            write_entity_profile_fields(profile_entity_member, existing_profile_fields)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error=f"Falha ao alterar o estado do {record_label_singular}.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

            status_action_label = "reativado" if next_state == "ativo" else "inativado"
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_success=f"{record_label_singular.capitalize()} {status_action_label} com sucesso.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        missing_required_labels: list[str] = []
        for field_key in active_section_field_keys:
            field_meta = field_meta_by_key.get(field_key) or {}
            field_type = _normalize_process_field_type(field_meta.get("field_type"))
            if field_type == "flag":
                continue
            if not bool(field_meta.get("is_required")):
                continue
            input_name = f"process_field__{field_key}"
            clean_value = _submitted_process_field_value_v1(submitted_form, input_name, field_type)
            if clean_value:
                continue
            field_label = str(field_meta.get("label") or field_key).strip() or field_key
            if field_label not in missing_required_labels:
                missing_required_labels.append(field_label)
        if missing_required_labels:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Preencha os campos obrigatórios: " + ", ".join(missing_required_labels) + ".",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        missing_required_quantity_labels: list[str] = []
        for rule in quantity_rules:
            rule_key = str(rule.get("key") or "").strip().lower()
            if rule_key not in submitted_quantity_values_by_rule:
                continue
            repeated_field_keys = [
                str(raw_field_key or "").strip().lower()
                for raw_field_key in rule.get("repeated_field_keys", [])
                if str(raw_field_key or "").strip()
            ]
            # Multiplicar com opcoes unicas: campo obrigatorio visivel precisa de pelo menos 1 item.
            if rule.get("mode") == "multiply_unique" and repeated_field_keys and not submitted_quantity_values_by_rule.get(rule_key):
                target_meta = field_meta_by_key.get(repeated_field_keys[0]) or {}
                if bool(target_meta.get("is_required")):
                    target_label = str(target_meta.get("label") or repeated_field_keys[0]).strip() or repeated_field_keys[0]
                    missing_required_quantity_labels.append(f"Adicione pelo menos um item em {target_label}")
            for item_index, item_values in enumerate(submitted_quantity_values_by_rule.get(rule_key, []), start=1):
                for repeated_field_key in repeated_field_keys:
                    field_meta = field_meta_by_key.get(repeated_field_key) or {}
                    if not bool(field_meta.get("is_required")):
                        continue
                    field_type = _normalize_process_field_type(field_meta.get("field_type"))
                    if field_type == "flag":
                        continue
                    clean_value = str(item_values.get(repeated_field_key) or "").strip()
                    if clean_value:
                        continue
                    field_label = str(field_meta.get("label") or repeated_field_key).strip() or repeated_field_key
                    composed_label = f"{rule.get('item_label') or 'Item'} {item_index} - {field_label}"
                    if composed_label not in missing_required_quantity_labels:
                        missing_required_quantity_labels.append(composed_label)

        if missing_required_quantity_labels:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Preencha os campos obrigatórios: " + ", ".join(missing_required_quantity_labels) + ".",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        for field_key in active_section_field_keys:
            storage_key = build_menu_process_field_storage_key(clean_menu_key, field_key)
            if storage_key:
                existing_profile_fields.pop(storage_key, None)
        for rule in quantity_rules:
            rule_key = str(rule.get("key") or "").strip().lower()
            if rule_key not in submitted_quantity_values_by_rule:
                continue
            quantity_storage_key = build_menu_process_quantity_storage_key(clean_menu_key, rule_key)
            if quantity_storage_key:
                existing_profile_fields.pop(quantity_storage_key, None)

        submitted_section_values: dict[str, str] = {}
        for field_key in active_section_field_keys:
            field_meta = field_meta_by_key.get(field_key) or {}
            field_type = _normalize_process_field_type(field_meta.get("field_type"))
            field_size = _normalize_process_field_size(field_meta.get("size"), field_type)
            input_name = f"process_field__{field_key}"
            storage_key = build_menu_process_field_storage_key(clean_menu_key, field_key)
            if not storage_key:
                continue

            if field_type == "flag":
                normalized_flag_value = "1" if str(submitted_form.get(input_name) or "").strip() == "1" else "0"
                if not absence_process_mode:
                    existing_profile_fields[storage_key] = normalized_flag_value
                submitted_section_values[field_key] = normalized_flag_value
                continue

            clean_value = str(submitted_form.get(input_name) or "").strip()
            if isinstance(field_size, int) and field_size > 0:
                clean_value = clean_value[:field_size]
            if clean_value:
                if not absence_process_mode:
                    existing_profile_fields[storage_key] = clean_value
                submitted_section_values[field_key] = clean_value

        for rule in quantity_rules:
            rule_key = str(rule.get("key") or "").strip().lower()
            if rule_key not in submitted_quantity_values_by_rule:
                continue
            serialized_quantity_values = serialize_menu_process_quantity_values(
                submitted_quantity_values_by_rule.get(rule_key, [])
            )
            quantity_storage_key = build_menu_process_quantity_storage_key(clean_menu_key, rule_key)
            if history_process_mode:
                if quantity_storage_key and serialized_quantity_values:
                    submitted_section_values[quantity_storage_key] = serialized_quantity_values
                continue
            if quantity_storage_key and serialized_quantity_values:
                existing_profile_fields[quantity_storage_key] = serialized_quantity_values

        if history_process_mode and not submitted_section_values:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error=f"Preencha ao menos um campo do {record_label_singular}.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        if history_process_mode and record_state_enabled:
            submitted_section_values["__estado"] = _normalize_process_state(
                submitted_form.get("process_state")
            )

        if absence_process_mode:
            start_date_value: date | None = None
            end_date_value: date | None = None
            for field_key in active_section_field_keys:
                field_meta = field_meta_by_key.get(field_key) or {}
                field_type = _normalize_process_field_type(field_meta.get("field_type"))
                if field_type != "date":
                    continue
                field_label = str(field_meta.get("label") or field_key).strip() or field_key
                raw_date_value = submitted_section_values.get(
                    field_key,
                    str(submitted_form.get(f"process_field__{field_key}") or "").strip(),
                )
                parsed_date = _parse_process_date_value(raw_date_value)
                if parsed_date is None:
                    continue
                if start_date_value is None and _is_start_date_field(field_key, field_label):
                    start_date_value = parsed_date
                if end_date_value is None and _is_end_date_field(field_key, field_label):
                    end_date_value = parsed_date
            if (
                start_date_value is not None
                and end_date_value is not None
                and end_date_value < start_date_value
            ):
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                        profile_error="Data fim não pode ser menor que a data início.",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

        success_message = "Dados atualizados com sucesso."
        if history_process_mode:
            if requested_history_action == "update" and requested_history_record_id:
                updated = False
                for row in existing_records:
                    if str(row.get("record_id") or "").strip() != requested_history_record_id:
                        continue
                    row["section_key"] = str(requested_section_key or "").strip()
                    # Regra "so leitura": campos bloqueados mantem o valor gravado neste registo.
                    previous_values = row.get("values") if isinstance(row.get("values"), dict) else {}
                    next_values = dict(submitted_section_values)
                    for locked_key in get_readonly_process_targets_from_rules(
                        process_setting.get("process_subsequent_fields"),
                        previous_values,
                        next_values,
                    ):
                        if locked_key in previous_values:
                            next_values[locked_key] = previous_values[locked_key]
                        else:
                            next_values.pop(locked_key, None)
                    row["values"] = next_values
                    updated = True
                    break
                if not updated:
                    return RedirectResponse(
                        url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                            profile_error=f"{record_label_singular.capitalize()} não encontrado para editar.",
                        ),
                        status_code=status.HTTP_303_SEE_OTHER,
                    )
                success_message = f"{record_label_singular.capitalize()} atualizado com sucesso."
            else:
                existing_records.insert(
                    0,
                    {
                        "record_id": uuid4().hex,
                        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                        "section_key": str(requested_section_key or "").strip(),
                        "values": dict(submitted_section_values),
                    },
                )
                success_message = f"{record_label_singular.capitalize()} criado com sucesso."

            if records_storage_key:
                serialized_records = serialize_menu_process_records(existing_records[:200])
                if serialized_records:
                    existing_profile_fields[records_storage_key] = serialized_records
                else:
                    existing_profile_fields.pop(records_storage_key, None)

        write_entity_profile_fields(profile_entity_member, existing_profile_fields)
        # Dados que a configuracao atual nao mostra (campo removido/oculto) nao ficam gravados.
        purge_hidden_process_data(
            session, clean_menu_key, apply=True, member=profile_entity_member, setting=process_setting
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Falha ao gravar os dados do processo.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

    return RedirectResponse(
        url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
            profile_success=success_message,
        ),
        status_code=status.HTTP_303_SEE_OTHER,
    )
