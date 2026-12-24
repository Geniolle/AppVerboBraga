from __future__ import annotations

import json
import re
from datetime import (
    date,
    datetime,
    timezone,
)
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4
from fastapi import (
    Request,
    status,
)
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from appgenesis.services.list_actions import disabled_list_actions_v1
from appgenesis.services.process_settings.multiply_link import (
    apply_multiply_quantity_link_v1,
    find_duplicate_unique_row_v1,
    multiply_quantity_blocked_message_v1,
    multiply_unique_duplicate_message_v1,
)
from appgenesis.db.session import SessionLocal
from appgenesis.models import Entity
from appgenesis.services.pending_records import apply_initial_value_v1
from appgenesis.services.system_fields import SYSTEM_FIELD_TYPES_V1
from appgenesis.services.department_people import (
    people_outside_department_v1,
    roles_not_assigned_to_person_v1,
    roles_outside_department_v1,
)
from appgenesis.services.auto_scale.drafts import ScaleConfigError, prepare_draft_values, sync_draft
from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1, load_department_record_scope_v1
from appgenesis.services.process_records_service import (
    uses_entity_records_v1,
    create_process_record,
    delete_process_record,
    get_process_record,
    list_process_records,
    update_process_record,
)
from appgenesis.services.unique_records import (
    SINGLE_SLOT_FIELDS_KEY,
    UNIQUE_FIELDS_KEY,
    has_duplicate_v1,
    is_slot_taken_v1,
    normalize_unique_fields_v1,
    unique_signature_v1,
)
from appgenesis.services.access_filter import (
    record_scope_for_menu_v1,
    hidden_tab_keys_v1,
    object_field_levels_v1,
)
from appgenesis.services.process_record_actions import Reason, record_action_reasons_v1
from appgenesis.services.dados_organizativos import date_allowed_by_entity_calendar_v1, entity_work_days_v1
from appgenesis.services.contactos_view import is_contactos_view
from appgenesis.services.equipa_view import editable_fields, is_equipa_view, team_rule, update_team_member
from appgenesis.services.own_records_view import keep_answer, own_records_config, save_own_answer
from appgenesis.services.scale_absences import track_absence
from appgenesis.services.auth import is_admin_user
from appgenesis.services.user_system import normalize_user_system_type_v1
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
from appgenesis.services.function_hidden_rules import function_hide_rules_by_menu_v1, with_function_hide_rules_v1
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
from appgenesis.dynamic_process_layout import resolve_dynamic_process_layout_config
from appgenesis.routes.profile.router import router
from appgenesis.routes.profile.handlers.profile_common import (
    _build_post_save_redirect_url_v6,
    _is_absence_process,
    _menu_action_denied_v1,
    _normalize_lookup_text,
    _normalize_process_field_required,
    _normalize_process_quantity_rules,
    _normalize_process_state,
)

PROCESS_FIELD_TYPES = {"text", "nome", "number", "email", "phone", "date", "flag", "list", "rows", "longtext"}
PROCESS_TEXTUAL_FIELD_TYPES = {"text", "nome", "number", "email", "phone"}
PROCESS_DEFAULT_FIELD_TYPE = "text"

def _normalize_process_field_type(raw_field_type: Any) -> str:
    clean_field_type = str(raw_field_type or PROCESS_DEFAULT_FIELD_TYPE).strip().lower()
    if clean_field_type in PROCESS_FIELD_TYPES:
        return clean_field_type
    return PROCESS_DEFAULT_FIELD_TYPE

def _normalize_process_field_size(raw_size: Any, field_type: str) -> int | None:
    if field_type not in PROCESS_TEXTUAL_FIELD_TYPES:
        return None
    try:
        parsed_size = int(str(raw_size or "").strip())
    except (TypeError, ValueError):
        return 255
    return max(1, min(parsed_size, 255))

def _is_negative_number_v1(raw_value: str) -> bool:
    try:
        return Decimal(str(raw_value).replace(",", ".")) < 0
    except InvalidOperation:
        return False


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

def _parse_process_date_value(raw_value: Any) -> date | None:
    clean_value = str(raw_value or "").strip()
    if not clean_value:
        return None
    for date_format in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(clean_value, date_format).date()
        except ValueError:
            continue
    return None

def _build_process_sections(process_visible_field_rows: Any) -> list[dict[str, Any]]:
    if not isinstance(process_visible_field_rows, list):
        return []

    section_map: dict[str, dict[str, Any]] = {}
    section_order: list[str] = []
    for raw_row in process_visible_field_rows:
        if not isinstance(raw_row, dict):
            continue
        field_key = str(raw_row.get("field_key") or "").strip().lower()
        if not field_key:
            continue
        header_key = str(raw_row.get("header_key") or "").strip().lower()
        section_key = header_key or "__geral__"
        if section_key not in section_map:
            section_map[section_key] = {"key": section_key, "fields": []}
            section_order.append(section_key)
        section_map[section_key]["fields"].append(field_key)

    sections = [section_map[section_key] for section_key in section_order if section_key in section_map]
    if len(sections) == 1 and str(sections[0].get("key") or "") == "__geral__":
        return [
            {"key": f"field:{field_key}", "fields": [field_key]}
            for field_key in sections[0].get("fields", [])
            if str(field_key or "").strip()
        ]
    return sections

def _resolve_process_section_fields(
    process_visible_field_rows: Any,
    requested_section_key: str,
) -> list[str]:
    sections = _build_process_sections(process_visible_field_rows)
    if not sections:
        return []

    clean_section_key = str(requested_section_key or "").strip()
    selected_section = next(
        (
            section
            for section in sections
            if str(section.get("key") or "") == clean_section_key
        ),
        None,
    )
    if selected_section is None:
        selected_section = sections[0]
    return [
        str(field_key or "").strip().lower()
        for field_key in selected_section.get("fields", [])
        if str(field_key or "").strip()
    ]

def _conditional_field_rule_met_v1(rule: Any, submitted_form: Any) -> bool:
    # Avalia editable_when / required_when: valor do campo de gatilho igual ao valor da regra.
    if not isinstance(rule, dict):
        return False
    trigger_field = str(rule.get("trigger_field") or "").strip().lower()
    trigger_value = str(rule.get("trigger_value") or "").strip().lower()
    operator = str(rule.get("operator") or "equals").strip().lower()
    submitted_trigger = str(submitted_form.get(f"process_field__{trigger_field}") or "").strip().lower()
    if not trigger_field:
        return False
    if operator == "is_not_empty":
        return bool(submitted_trigger)
    return submitted_trigger == trigger_value


def _submitted_process_field_value_v1(submitted_form: Any, input_name: str, field_type: str) -> str:
    # Lista em checkbox envia varios valores com o mesmo nome: junta como "a, b".
    if field_type == "list" and hasattr(submitted_form, "getlist"):
        values = [str(raw or "").strip() for raw in submitted_form.getlist(input_name)]
        return ", ".join(value for value in values if value)
    return str(submitted_form.get(input_name) or "").strip()


def _normalize_rows_submission_v1(raw_value: Any, row_fields: list[dict[str, Any]]) -> tuple[list[dict[str, str]], list[int]]:
    # Campo "rows" (ex.: Musica + Tom): devolve as linhas preenchidas e os numeros das linhas incompletas.
    try:
        raw_rows = json.loads(str(raw_value or "[]"))
    except (TypeError, ValueError):
        return [], []
    if not isinstance(raw_rows, list):
        return [], []
    keys = [str(field.get("key") or "") for field in row_fields]
    required_keys = [str(field.get("key") or "") for field in row_fields if field.get("required")]
    clean_rows: list[dict[str, str]] = []
    incomplete_rows: list[int] = []
    for raw_row in raw_rows[:50]:
        if not isinstance(raw_row, dict):
            continue
        clean_row = {key: str(raw_row.get(key) or "").strip()[:200] for key in keys if key}
        if not any(clean_row.values()):
            continue
        row_number = len(clean_rows) + 1
        if any(not clean_row.get(key) for key in required_keys):
            incomplete_rows.append(row_number)
        clean_rows.append(clean_row)
    return [row for index, row in enumerate(clean_rows, start=1) if index not in incomplete_rows], incomplete_rows


WEEKDAY_NAMES_PT_V1 = (
    "Segunda-feira",
    "Terça-feira",
    "Quarta-feira",
    "Quinta-feira",
    "Sexta-feira",
    "Sábado",
    "Domingo",
)


def _apply_auto_document_number_v1(values: dict[str, str], field_key: str, meta: dict[str, Any]) -> None:
    """Numero calculado a partir de uma data (ex.: Entradas: R + AAMMDD da Data), como uma formula."""
    rule = meta.get("auto_document_number")
    if not isinstance(rule, dict):
        return
    date_key = str(rule.get("date_field") or "").strip().lower()
    prefix = str(rule.get("prefix") or "")
    try:
        parsed_date = datetime.strptime(str(values.get(date_key) or ""), "%Y-%m-%d")
    except ValueError:
        values.pop(field_key, None)
        return
    if str(rule.get("format") or "") == "weekday":
        values[field_key] = WEEKDAY_NAMES_PT_V1[parsed_date.weekday()]
        return
    values[field_key] = f"{prefix}{parsed_date.strftime('%y%m%d')}"


def _logged_entity_number_v1(session: Session, entity_id: int | None) -> str:
    if entity_id is None:
        return ""
    number = session.execute(select(Entity.entity_number).where(Entity.id == int(entity_id))).scalar_one_or_none()
    return str(number or "").strip()


def _logged_user_full_name_v1(session: Session, user_id: int) -> str:
    full_name = session.execute(
        select(Member.full_name).join(User, User.member_id == Member.id).where(User.id == user_id)
    ).scalar_one_or_none()
    return str(full_name or "").strip()


def _record_state_from_status_value_v1(raw_value: Any) -> str | None:
    """Campo Estado do registo (ex.: Ativo/Inativo) -> estado do registo; None se vazio/desconhecido."""
    clean_value = str(raw_value or "").strip().lower()
    if clean_value in {"inativo", "inactive"}:
        return "inativo"
    if clean_value in {"ativo", "active"}:
        return "ativo"
    return None


def _record_status_label_v1(state: str) -> str:
    return "Inativo" if state == "inativo" else "Ativo"


def _actor_entity_member_id_v1(session: Session, user_id: int, entity_id: int) -> int | None:
    """Pessoa (entity_members) do utilizador logado na entidade; usada para a regra de lider."""
    user = session.get(User, user_id)
    if user is None or user.member_id is None:
        return None
    member = session.get(Member, user.member_id)
    if member is None:
        return None
    actor = get_or_create_profile_entity_member(session, member, entity_id)
    return int(actor.id) if actor is not None else None


def _can_manage_departments_v1(session: Session, user_id: int, values: Any) -> bool:
    """Admin (owner) e Legado gerem departamentos de qualquer pessoa, sem ser lider."""
    if not isinstance(values, dict) or "departamento_cargo" not in values:
        return False
    user = session.get(User, user_id)
    if user is None:
        return False
    return is_admin_user(session, user.id, user.login_email or "") or normalize_user_system_type_v1(user.system_type) == "legado"


def _actor_leader_for_values_v1(session: Session, user_id: int, entity_id: int, values: Any) -> int | None:
    """So pesquisa a pessoa do utilizador quando o pedido traz Departamento + Cargo (regra de lider)."""
    if not isinstance(values, dict) or "departamento_cargo" not in values:
        return None
    return _actor_entity_member_id_v1(session, user_id, entity_id)


def _record_action_reasons_v1(
    session: Session, *, action: str, entity_id: int, user_id: int, menu_key: str, record: dict[str, Any]
) -> list[Reason]:
    """Motivos (E2) que impedem `action` neste registo. A permissao no menu ja foi validada pelo guarda _menu_action_denied_v1."""
    return record_action_reasons_v1(
        action=action,
        menu_key=menu_key,
        menu_visible=True,
        granted_actions=frozenset({action}),
        record_scope=record_scope_for_menu_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key),
        record_owner_id=record.get("created_by_user_id"),
        user_id=user_id,
        record_state=record.get("state"),
        section_key=record.get("section_key"),
        hidden_tabs=frozenset(),
    )


def _save_equipa_v1(
    *,
    session: Session,
    submitted_form: Any,
    process_setting: dict[str, Any],
    menu_key: str,
    history_action: str,
    record_id: str,
    entity_id: int,
    user_id: int,
) -> RedirectResponse:
    """Equipa: só se altera a função no departamento e a escala, e só da equipa de quem grava."""

    def _redirect(**params: Any) -> RedirectResponse:
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, menu=menu_key, **params),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if history_action != "update":
        return _redirect(profile_error="Aqui só se alteram a função no departamento e a escala.")
    rules, fields = process_setting.get("process_quantity_fields"), process_setting.get("process_additional_fields")
    levels = object_field_levels_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    editable = editable_fields(rules, fields, levels)
    if not editable:
        return _redirect(profile_error="Sem permissão para alterar a função no departamento.")
    payload = submitted_form.get("process_quantity_payload__" + team_rule(rules, fields)["key"])
    try:
        found = update_team_member(
            session, entity_id=entity_id, viewer_user_id=user_id, record_id=record_id, payload=payload,
            editable=editable,
        )
    except PermissionError:
        return _redirect(profile_error="Só o líder do departamento pode alterar estes dados.")
    except ValueError as exc:
        return _redirect(profile_error=str(exc))
    if not found:
        return _redirect(profile_error="Registo não encontrado.")
    session.commit()
    return _redirect(profile_success="Registo atualizado com sucesso.")


def _save_own_answer_v1(
    *,
    session: Session,
    submitted_form: Any,
    menu_config: dict[str, Any],
    menu_key: str,
    history_action: str,
    record_id: str,
    entity_id: int,
    user_id: int,
) -> RedirectResponse:
    """Vista "os meus registos": só se grava a resposta, e só num registo de quem responde."""

    def _redirect(**params: Any) -> RedirectResponse:
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, menu=menu_key, **params),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    answer_key = own_records_config(menu_config)["answer"]
    levels = object_field_levels_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    if history_action != "update" or (levels is not None and not levels.get(answer_key)):
        return _redirect(profile_error="Aqui só pode responder às suas escalas.")
    try:
        found = save_own_answer(
            session, entity_id=entity_id, menu_config=menu_config, viewer_user_id=user_id, record_id=record_id,
            answer=submitted_form.get(f"process_field__{answer_key}"),
        )
    except ValueError as exc:
        return _redirect(profile_error=str(exc))
    if not found:
        return _redirect(profile_error="Registo não encontrado.")
    session.commit()
    return _redirect(profile_success="Resposta guardada com sucesso.")


def _save_entity_process_record(
    *,
    session: Session,
    submitted_form: Any,
    process_setting: dict[str, Any],
    menu_key: str,
    section_key: str,
    section_field_keys: list[str],
    history_action: str,
    record_id: str,
    entity_id: int,
    user_id: int,
    menu_settings: Any = (),
) -> RedirectResponse:
    """Criar, editar, mudar estado ou eliminar um registo de processo partilhado por entidade."""
    if is_equipa_view(menu_key):
        return _save_equipa_v1(
            session=session,
            submitted_form=submitted_form,
            process_setting=process_setting,
            menu_key=menu_key,
            history_action=history_action,
            record_id=record_id,
            entity_id=entity_id,
            user_id=user_id,
        )
    if own_records_config(process_setting.get("menu_config")):
        return _save_own_answer_v1(
            session=session,
            submitted_form=submitted_form,
            menu_config=process_setting["menu_config"],
            menu_key=menu_key,
            history_action=history_action,
            record_id=record_id,
            entity_id=entity_id,
            user_id=user_id,
        )
    # Condicao "Registos do departamento da funcao": fora desses departamentos, o registo nao existe para o utilizador.
    department_scope = None
    if record_scope_for_menu_v1(
        session, entity_id=entity_id, user_id=user_id, menu_key=menu_key
    ) == DEPARTMENT_RECORD_SCOPE_V1:
        department_scope = load_department_record_scope_v1(
            session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, process_setting=process_setting
        )
        scoped_record = (
            get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
            if record_id else None
        )
        if scoped_record and not department_scope.allows(
            scoped_record.get("values"), scoped_record.get("created_by_user_id")
        ):
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(
                    submitted_form, menu=menu_key, profile_error="Registo não encontrado."
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
    # Acao desligada no processo: a aba do registo manda, mesmo que o pedido indique outra.
    list_action = {"delete": "eliminar", "update": "editar"}.get(history_action)
    if list_action and record_id:
        record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        if record and list_action in disabled_list_actions_v1(process_setting.get("menu_config"), record.get("section_key")):
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(
                    submitted_form, menu=menu_key, profile_error="Ação desligada neste processo."
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
    # Eliminar: motivos do servico E2 (registo de outro, registo ativo). Editar: regra antiga.
    if history_action == "delete" and record_id:
        delete_record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        if delete_record:
            codes = {reason.code for reason in _record_action_reasons_v1(
                session, action="eliminar", entity_id=entity_id, user_id=user_id, menu_key=menu_key, record=delete_record,
            )}
            if "REGISTO_DE_OUTRO" in codes:
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(
                        submitted_form, menu=menu_key, profile_error="Registo não encontrado."
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )
            if "REGISTO_ATIVO" in codes:
                return RedirectResponse(
                    url=_build_post_save_redirect_url_v6(
                        submitted_form, menu=menu_key, profile_error="Só se eliminam registos inativos."
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )
    # Condicao "Registo do utilizador" (E2): editar/mudar estado so o que o proprio criou.
    if history_action in {"update", "toggle_status"} and record_id:
        edit_record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        if edit_record and any(
            reason.code == "REGISTO_DE_OUTRO"
            for reason in _record_action_reasons_v1(
                session, action="editar", entity_id=entity_id, user_id=user_id, menu_key=menu_key, record=edit_record,
            )
        ):
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(
                    submitted_form, menu=menu_key, profile_error="Registo não encontrado."
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
    # Eliminar nao le campos do formulario; a permissao "eliminar" e validada na rota.
    if history_action == "delete":
        # Contactos nao tem linhas em process_records: o servico devolve False.
        deleted = delete_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        if deleted:
            session.commit()
            result = {"profile_success": "Registo eliminado com sucesso."}
        else:
            result = {"profile_error": "Só se eliminam registos inativos."}
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, menu=menu_key, **result),
            status_code=status.HTTP_303_SEE_OTHER,
        )
    field_meta_by_key = {
        str(option.get("key") or "").strip().lower(): option
        for option in (process_setting.get("process_field_options") or [])
        if isinstance(option, dict)
    }
    status_field_key = str(process_setting.get("process_record_status_field_key") or "").strip().lower()
    values: dict[str, str] = {}
    missing_labels: list[str] = []
    # Objeto de autorizacao: campos so de visualizar (Alterar desligado) nao podem mudar.
    object_levels = object_field_levels_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    readonly_object_keys = {key for key, can_edit in (object_levels or {}).items() if not can_edit}
    stored_values: dict[str, Any] = {}
    stored_record: dict[str, Any] | None = None
    if history_action in {"update", "toggle_status"} and record_id:
        stored_record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        stored_values = (stored_record or {}).get("values") or {}
    # Regra "so leitura" (Campos subsequentes): cumprida no gravado e no enviado, o campo mantem o valor gravado.
    submitted_values_for_rules = {
        key: _submitted_process_field_value_v1(
            submitted_form,
            f"process_field__{key}",
            _normalize_process_field_type(option.get("field_type")),
        )
        for key, option in field_meta_by_key.items()
    }
    # Campo que o perfil nao mostra nao vem no formulario: as regras usam o valor gravado.
    if object_levels is not None:
        for key in submitted_values_for_rules:
            if key not in object_levels:
                submitted_values_for_rules[key] = str(stored_values.get(key) or "")
    rule_locked_keys = get_readonly_process_targets_from_rules(
        process_setting.get("process_subsequent_fields"),
        stored_values,
        submitted_values_for_rules,
    )
    # Campo oculto por Campos subsequentes nao e obrigatorio (ex.: Resolucao so com incidente ativo).
    rule_hidden_keys = get_hidden_process_targets_from_rules(
        process_setting.get("process_subsequent_fields"),
        submitted_values_for_rules,
    )
    blocked_labels: list[str] = []
    negative_labels: list[str] = []
    calendar_labels: list[str] = []
    for field_key in section_field_keys:
        meta = field_meta_by_key.get(field_key) or {}
        # Criado por / Criado em vem das colunas do registo: nunca se grava nem e obrigatorio.
        if str(meta.get("field_type") or "").strip().lower() in SYSTEM_FIELD_TYPES_V1:
            continue
        field_type = _normalize_process_field_type(meta.get("field_type"))
        if field_key in rule_locked_keys:
            stored_locked_value = str(stored_values.get(field_key) or "")
            if stored_locked_value:
                values[field_key] = stored_locked_value
            continue
        auto_fill_kind = str(meta.get("auto_fill") or "").strip().lower()
        # Campo fora do Objeto do perfil nao esta no formulario: mantem o gravado e nunca e obrigatorio.
        if object_levels is not None and field_key not in object_levels and not auto_fill_kind:
            stored_hidden_value = str(stored_values.get(field_key) or "")
            if stored_hidden_value:
                values[field_key] = stored_hidden_value
            continue
        raw_value = _submitted_process_field_value_v1(submitted_form, f"process_field__{field_key}", field_type)
        # Preenchido pelo servidor, sempre so leitura (sem opcao de editar).
        auto_fill_locked = bool(auto_fill_kind)
        if auto_fill_kind == "utilizador_logado" and (auto_fill_locked or not raw_value):
            raw_value = _logged_user_full_name_v1(session, user_id)
        if auto_fill_kind == "entidade_logada" and (auto_fill_locked or not raw_value):
            raw_value = _logged_entity_number_v1(session, entity_id)
        # Editar nao troca quem criou: o valor automatico gravado mantem-se.
        if auto_fill_locked and stored_values.get(field_key):
            raw_value = str(stored_values[field_key])
        if field_key in readonly_object_keys and not str(meta.get("auto_fill") or "").strip():
            stored_value = str(stored_values.get(field_key) or "")
            if field_type == "flag":
                changed_value = ("1" if raw_value == "1" else "0") != ("1" if stored_value == "1" else "0")
            else:
                changed_value = raw_value != stored_value
            if changed_value:
                blocked_labels.append(str(meta.get("label") or field_key))
            if stored_value:
                values[field_key] = stored_value
            continue
        if field_type == "flag":
            values[field_key] = "1" if raw_value == "1" else "0"
            continue
        if meta.get("text_format") == "sentence" and raw_value:
            # Regra de formato: minusculas com a primeira letra em maiuscula (ex.: Musicas).
            raw_value = raw_value[:1].upper() + raw_value[1:].lower()
        for capitalize_word in meta.get("capitalize_words") or []:
            # Palavras com maiuscula fixa (ex.: Deus), em qualquer ponto do texto.
            raw_value = re.sub(rf"{re.escape(capitalize_word)}", capitalize_word, raw_value, flags=re.IGNORECASE)
        editable_rule = meta.get("editable_when")
        if editable_rule and not _conditional_field_rule_met_v1(editable_rule, submitted_form):
            # Campo nao editavel nesta situacao: nao grava valor.
            continue
        required_rule = meta.get("required_when")
        if required_rule:
            is_required_now = _conditional_field_rule_met_v1(required_rule, submitted_form)
        else:
            is_required_now = _normalize_process_field_required(meta.get("is_required", meta.get("required")))
        if field_type == "rows":
            clean_rows, incomplete_rows = _normalize_rows_submission_v1(raw_value, meta.get("row_fields") or [])
            if clean_rows:
                values[field_key] = json.dumps(clean_rows, ensure_ascii=False)
            elif is_required_now and not incomplete_rows and field_key not in rule_hidden_keys:
                missing_labels.append(str(meta.get("label") or field_key))
            for row_number in incomplete_rows:
                missing_labels.append(f"{meta.get('label') or field_key} (linha {row_number})")
            continue
        if field_type == "number" and not meta.get("allow_negative") and _is_negative_number_v1(raw_value):
            negative_labels.append(str(meta.get("label") or field_key))
        if field_type == "date" and meta.get("use_entity_calendar") and raw_value:
            # Calendario da entidade: so dias de trabalho configurados. Sem dias configurados nao limita.
            entity_work_days = entity_work_days_v1(session, entity_id)
            parsed_calendar_date = _parse_process_date_value(raw_value)
            if parsed_calendar_date is not None and not date_allowed_by_entity_calendar_v1(entity_work_days, parsed_calendar_date):
                calendar_labels.append(str(meta.get("label") or field_key))
        if raw_value:
            values[field_key] = raw_value
        elif is_required_now and field_key not in rule_hidden_keys:
            missing_labels.append(str(meta.get("label") or field_key))

    for field_key in section_field_keys:
        _apply_auto_document_number_v1(values, field_key, field_meta_by_key.get(field_key) or {})

    def _redirect(**params: Any) -> RedirectResponse:
        return RedirectResponse(
            url=_build_post_save_redirect_url_v6(submitted_form, menu=menu_key, **params),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    # Ativar/inativar nao grava campos do formulario: nao ha alteracao a recusar.
    if blocked_labels and history_action != "toggle_status":
        return _redirect(profile_error=f"Sem permissão para alterar: {', '.join(blocked_labels)}.")
    if negative_labels:
        return _redirect(profile_error=f"Valor negativo não permitido: {', '.join(negative_labels)}.")
    if calendar_labels:
        return _redirect(profile_error=f"Data fora dos dias de trabalho da entidade: {', '.join(calendar_labels)}.")

    # Criar ou passar um registo para um departamento onde nao tem a funcao: recusado.
    if department_scope and not missing_labels and history_action != "toggle_status" and not department_scope.allows(
        values, stored_record.get("created_by_user_id") if stored_record else user_id
    ):
        return _redirect(profile_error="O seu perfil só permite registos dos departamentos onde tem esta função.")
    # Lista "Pessoas do mesmo departamento": a pessoa tem de servir no departamento do registo.
    if not missing_labels and history_action != "toggle_status":
        people_labels = people_outside_department_v1(
            session,
            entity_id=entity_id,
            process_setting=process_setting,
            values=values,
            stored_values=stored_values,
            allowed_departments=department_scope.departments if department_scope else None,
        )
        if people_labels:
            return _redirect(
                profile_error=f"A pessoa escolhida não serve no departamento do registo: {', '.join(people_labels)}."
            )
        # Lista "Cargos do departamento": o cargo tem de estar registado no departamento do registo.
        role_labels = roles_outside_department_v1(
            session,
            entity_id=entity_id,
            process_setting=process_setting,
            values=values,
            stored_values=stored_values,
            allowed_departments=department_scope.departments if department_scope else None,
        )
        if role_labels:
            return _redirect(
                profile_error=f"A opção escolhida não existe no departamento do registo: {', '.join(role_labels)}."
            )
        # Com campo de pessoa no registo, o cargo tem de estar atribuido a pessoa escolhida.
        unassigned_labels = roles_not_assigned_to_person_v1(
            session,
            entity_id=entity_id,
            process_setting=process_setting,
            values=values,
            stored_values=stored_values,
            allowed_departments=department_scope.departments if department_scope else None,
        )
        if unassigned_labels:
            return _redirect(
                profile_error=(
                    "A opção escolhida não está atribuída a esta pessoa no departamento do registo: "
                    f"{', '.join(unassigned_labels)}."
                )
            )
    # Multiplicar: os itens ficam no proprio registo (values_json), com chave = rule_key.
    for rule in _normalize_process_quantity_rules(process_setting.get("process_quantity_fields")):
        rule_key = str(rule.get("key") or "").strip().lower()
        rule_mode_saved = str(rule.get("mode") or "")
        if rule_mode_saved not in {"multiply", "multiply_unique"} or not rule_key:
            continue
        repeated_field_keys = [
            str(raw_field_key or "").strip().lower()
            for raw_field_key in rule.get("repeated_field_keys", [])
            if str(raw_field_key or "").strip()
        ]
        if not repeated_field_keys:
            continue
        rule_header_key = str(rule.get("header_key") or "").strip().lower()
        if rule_header_key:
            applies_to_section = rule_header_key == str(section_key or "").strip().lower()
        else:
            applies_to_section = repeated_field_keys[0] in section_field_keys
        if not applies_to_section:
            continue
        parsed_items = parse_menu_process_quantity_values(
            str(submitted_form.get(f"process_quantity_payload__{rule_key}") or "").strip()
        )
        record_items: list[dict[str, str]] = []
        seen_unique_values: set[str] = set()
        for raw_item in parsed_items[: int(rule.get("max_items") or 1)]:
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
            # Multiplicar com opcoes unicas: cada opcao so pode ser usada uma vez.
            if rule_mode_saved == "multiply_unique":
                unique_value = clean_item.get(repeated_field_keys[0], "")
                if not unique_value or unique_value in seen_unique_values:
                    continue
                seen_unique_values.add(unique_value)
            record_items.append(clean_item)
        duplicate_row = find_duplicate_unique_row_v1(record_items, rule.get("unique_fields") or [])
        if duplicate_row:
            return _redirect(
                profile_error=multiply_unique_duplicate_message_v1(
                    str(rule.get("label") or rule_key),
                    [str((field_meta_by_key.get(key) or {}).get("label") or key) for key in rule.get("unique_fields") or []],
                    duplicate_row,
                )
            )
        # Campo de quantidade: o numero manda no numero de linhas.
        quantity_key = str(rule.get("quantity_field_key") or "")
        if quantity_key in field_meta_by_key:
            old_value = stored_values.get(quantity_key)
            record_items, blocked = apply_multiply_quantity_link_v1(
                record_items,
                parse_menu_process_quantity_values(stored_values.get(rule_key)),
                values.get(quantity_key, old_value),
                old_value,
                int(rule.get("max_items") or 1),
            )
            if blocked:
                quantity_label = str(field_meta_by_key[quantity_key].get("label") or quantity_key)
                return _redirect(
                    profile_error=multiply_quantity_blocked_message_v1(
                        quantity_label,
                        str(rule.get("label") or rule_key),
                        len(parse_menu_process_quantity_values(stored_values.get(rule_key))),
                    )
                )
        values[rule_key] = json.dumps(record_items, ensure_ascii=False)

    # Estado do registo: so muda quem ve e altera o campo de estado (a mesma regra que o esconde).
    can_change_state = object_levels is None or not status_field_key or (
        status_field_key in object_levels and status_field_key not in readonly_object_keys
    )
    # Campo Estado real define o estado; sem ele vale o seletor do formulario. None = nao muda.
    if status_field_key in field_meta_by_key:
        new_state = _record_state_from_status_value_v1(values.get(status_field_key))
    elif can_change_state:
        new_state = _record_state_from_status_value_v1(submitted_form.get("process_state"))
    else:
        new_state = None

    apply_initial_value_v1(process_setting.get("menu_config"), values, stored_values)
    keep_answer(process_setting.get("menu_config"), values, stored_values)

    unique_field_keys = normalize_unique_fields_v1((process_setting.get("menu_config") or {}).get(UNIQUE_FIELDS_KEY))

    slot_field_keys = normalize_unique_fields_v1((process_setting.get("menu_config") or {}).get(SINGLE_SLOT_FIELDS_KEY))

    # Rascunho da escala automatica: os outros menus passam sem alteracao.
    draft_context = {"entity_id": entity_id, "menu_key": menu_key, "menu_config": process_setting.get("menu_config")}

    def _rule_labels(field_keys: list[str]) -> str:
        return ", ".join(str((field_meta_by_key.get(key) or {}).get("label") or key) for key in field_keys)

    def _duplicate_redirect(final_values: dict[str, Any], final_state: str) -> RedirectResponse | None:
        if final_state == "inativo":
            return None
        # Sem mexer nos campos da regra, um duplicado antigo continua a poder ser editado.
        was_active = stored_record and str(stored_record.get("state") or "").strip().lower() != "inativo"
        unique_keys, slot_keys = (
            [] if was_active and unique_signature_v1(keys, final_values) == unique_signature_v1(keys, stored_values) else keys
            for keys in (unique_field_keys, slot_field_keys)
        )
        if not unique_keys and not slot_keys:
            return None
        # shortcut: sem indice unico na BD; dois pedidos no mesmo instante podem passar os dois.
        records = list_process_records(session, entity_id=entity_id, menu_key=menu_key, state="ativo")
        own_id = record_id if stored_record else ""
        if has_duplicate_v1(unique_keys, final_values, records, own_id):
            return _redirect(profile_error=f"Já existe um registo com os mesmos dados: {_rule_labels(unique_keys)}.")
        hidden_keys = get_hidden_process_targets_from_rules(
            process_setting.get("process_subsequent_fields"), final_values
        )
        if slot_keys and is_slot_taken_v1(slot_keys, final_values, records, own_id, hidden_keys):
            return _redirect(profile_error=f"Esta vaga já está ocupada por outro registo: {_rule_labels(slot_keys)}.")
        return None

    if history_action in {"update", "toggle_status"}:
        if not record_id:
            return _redirect(profile_error="Registo não identificado.")
        if history_action == "toggle_status":
            if not can_change_state:
                return _redirect(profile_error="Sem permissão para alterar o estado.")
            requested_state = str(submitted_form.get("history_record_state") or "").strip().lower()
            if requested_state == "ativo" and (stored_record or {}).get("expired"):
                return _redirect(profile_error="A data já passou: altere a data para reativar.")
            duplicate = _duplicate_redirect(stored_values, requested_state)
            if duplicate:
                return duplicate
            # Campo Estado do formulario acompanha o estado do registo.
            merged_values = dict(stored_values)
            if status_field_key in field_meta_by_key and requested_state in {"ativo", "inativo"}:
                merged_values[status_field_key] = _record_status_label_v1(requested_state)
            absence_message = track_absence(
                session, entity_id=entity_id, menu_key=menu_key, values=merged_values,
                user_id=(stored_record or {}).get("created_by_user_id"), menu_settings=menu_settings,
            ) if requested_state == "ativo" else ""
            try:
                changed = update_process_record(
                    session,
                    entity_id=entity_id,
                    menu_key=menu_key,
                    record_id=record_id,
                    values=merged_values if merged_values else None,
                    state=requested_state or None,
                    actor_entity_member_id=_actor_leader_for_values_v1(session, user_id, entity_id, merged_values),
                    can_manage_departments=_can_manage_departments_v1(session, user_id, merged_values),
                )
            except PermissionError:
                return _redirect(profile_error="Só o líder do departamento pode alterar estes departamentos.")
            except ValueError as exc:
                return _redirect(profile_error=str(exc))
        else:
            if missing_labels:
                return _redirect(profile_error=f"Preencha: {', '.join(missing_labels)}.")
            duplicate = _duplicate_redirect(
                values, new_state or str((stored_record or {}).get("state") or "ativo")
            )
            if duplicate:
                return duplicate
            try:
                values = prepare_draft_values(
                    session, **draft_context, values=values, stored_values=stored_values, record_id=record_id
                )
                absence_message = track_absence(
                    session, entity_id=entity_id, menu_key=menu_key, values=values,
                    user_id=(stored_record or {}).get("created_by_user_id"), menu_settings=menu_settings,
                )
                changed = update_process_record(
                    session,
                    entity_id=entity_id,
                    menu_key=menu_key,
                    record_id=record_id,
                    values=values,
                    # Vencido: o "inativo" vem da data, não se grava.
                    state=None if (stored_record or {}).get("expired") and new_state == "inativo" else new_state,
                    actor_entity_member_id=_actor_leader_for_values_v1(session, user_id, entity_id, values),
                    can_manage_departments=_can_manage_departments_v1(session, user_id, values),
                )
            except PermissionError:
                return _redirect(profile_error="Só o líder do departamento pode alterar estes departamentos.")
            except ValueError as exc:
                return _redirect(profile_error=str(exc))
        if not changed:
            return _redirect(profile_error="Registo não encontrado.")
        try:
            draft_message = sync_draft(session, **draft_context, record_id=record_id, user_id=user_id)
        except ValueError as exc:
            session.rollback()
            return _redirect(profile_error=str(exc))
        session.commit()
        return _redirect(profile_success=draft_message or absence_message or "Registo atualizado com sucesso.")

    if is_contactos_view(menu_key):
        return _redirect(profile_error="Contactos é só de exibição: a pessoa entra por conta ou convite.")
    if missing_labels:
        return _redirect(profile_error=f"Preencha: {', '.join(missing_labels)}.")
    duplicate = _duplicate_redirect(values, new_state or "ativo")
    if duplicate:
        return duplicate
    try:
        values = prepare_draft_values(session, **draft_context, values=values, stored_values={})
        absence_message = track_absence(
            session, entity_id=entity_id, menu_key=menu_key, values=values, user_id=user_id,
            menu_settings=menu_settings,
        )
        created_id = create_process_record(
            session,
            entity_id=entity_id,
            menu_key=menu_key,
            values=values,
            section_key=section_key,
            state=new_state or "ativo",
            created_by_user_id=user_id,
        )
        draft_message = sync_draft(session, **draft_context, record_id=created_id, user_id=user_id)
    except ScaleConfigError as exc:
        session.rollback()
        return _redirect(profile_error=str(exc))
    session.commit()
    return _redirect(profile_success=draft_message or absence_message or "Registo criado com sucesso.")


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
    # Acao exigida: eliminar (delete), editar (update / estado) ou criar (novo registo).
    if requested_history_action == "delete":
        required_process_action = ("eliminar",)
    elif requested_history_action in {"update", "toggle_status"}:
        required_process_action = ("editar",)
    else:
        required_process_action = ("criar",)
    if clean_menu_key and _menu_action_denied_v1(request, clean_menu_key, required_process_action):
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
        # Campos ocultos por funcao: regras da funcao do utilizador valem so para ele (e para a limpeza).
        process_setting = with_function_hide_rules_v1(
            process_setting,
            function_hide_rules_by_menu_v1(
                session, entity_id=get_session_entity_id(request), user_id=current_user["id"]
            ).get(clean_menu_key, []),
        )
        quantity_rules = _normalize_process_quantity_rules(
            process_setting.get("process_quantity_fields")
        )
        dynamic_process_layout_config_v1 = resolve_dynamic_process_layout_config(
            clean_menu_key,
            str(process_setting.get("label") or clean_menu_key),
            process_setting.get("menu_config")
            if isinstance(process_setting.get("menu_config"), dict)
            else process_setting,
            visible_field_rows=process_setting.get("process_visible_field_rows"),
            field_options=process_setting.get("process_field_options"),
        )
        absence_process_mode = _is_absence_process(clean_menu_key, process_setting)
        history_process_mode = bool(
            dynamic_process_layout_config_v1.get("uses_record_history")
        )
        record_label_singular = str(
            dynamic_process_layout_config_v1.get("singular_label") or "registo"
        ).strip() or "registo"
        record_state_enabled = bool(
            dynamic_process_layout_config_v1.get("state_enabled")
        )
        if requested_history_action not in {"", "create", "update", "delete", "toggle_status"}:
            requested_history_action = "create"
        if not history_process_mode:
            requested_history_action = "create"

        hidden_tabs = hidden_tab_keys_v1(
            session, entity_id=get_session_entity_id(request), user_id=current_user["id"], menu_key=clean_menu_key
        )
        if str(requested_section_key or "").strip().lower() in hidden_tabs:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Sem acesso a esta aba.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        # Acoes desligadas no processo (por aba): "copiar" e um novo registo, so se esconde no ecra.
        list_action = {"delete": "eliminar", "update": "editar"}.get(requested_history_action)
        view_section_key = str(submitted_form.get("view_section_key") or "").strip()
        if list_action and list_action in disabled_list_actions_v1(
            process_setting.get("menu_config"), requested_section_key, view_section_key or requested_section_key
        ):
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Ação desligada neste processo.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        section_field_keys = _resolve_process_section_fields(
            [
                row for row in (process_setting.get("process_visible_field_rows") or [])
                if str(row.get("header_key") or "").strip().lower() not in hidden_tabs
            ],
            requested_section_key,
        )
        # Regras Multiplicar sem cabecalho: a secao inclui os campos repetidos (removidos abaixo).
        section_field_keys_for_rules = list(section_field_keys)
        quantity_repeated_field_keys = {
            repeated_field_key
            for rule in quantity_rules
            for repeated_field_key in rule.get("repeated_field_keys", [])
        }
        section_field_keys = [
            field_key
            for field_key in section_field_keys
            if field_key not in quantity_repeated_field_keys
        ]
        if not section_field_keys:
            return RedirectResponse(
                url=_build_post_save_redirect_url_v6(submitted_form, menu=clean_menu_key,
                    profile_error="Sem campos configurados para esta aba.",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        if uses_entity_records_v1(clean_menu_key, process_setting.get("menu_config")):
            return _save_entity_process_record(
                session=session,
                submitted_form=submitted_form,
                process_setting=process_setting,
                menu_key=clean_menu_key,
                section_key=requested_section_key,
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
