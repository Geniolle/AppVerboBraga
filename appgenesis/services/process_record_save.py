"""Gravar registos de processo: as mesmas regras para o site e para o app. docs/specs/gravacao-registos-v1.md

Nao conhece pedidos HTTP nem redirecionamentos: recebe quem grava e os valores, devolve SaveResult.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.dynamic_process_layout import resolve_dynamic_process_layout_config
from appgenesis.models import Entity, Member, User
from appgenesis.services.access_filter import hidden_tab_keys_v1, object_field_levels_v1, record_scope_for_menu_v1
from appgenesis.services.auth import is_admin_user
from appgenesis.services.auto_scale.drafts import ScaleConfigError, prepare_draft_values, sync_draft
from appgenesis.services.auto_scale.sharing import sharing_conflict_v1
from appgenesis.services.contactos_view import is_contactos_view
from appgenesis.services.dados_organizativos import date_allowed_by_entity_calendar_v1, entity_work_days_v1
from appgenesis.services.department_people import (
    people_outside_department_v1,
    roles_not_assigned_to_person_v1,
    roles_outside_department_v1,
)
from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1, load_department_record_scope_v1
from appgenesis.services.entity_scoped_sync import get_or_create_profile_entity_member
from appgenesis.services.expiry_records import deletable_while_active_v1
from appgenesis.services.equipa_view import editable_fields, is_equipa_view, team_rule, update_team_member
from appgenesis.services.function_hidden_rules import function_hide_rules_by_menu_v1, with_function_hide_rules_v1
from appgenesis.services.list_actions import disabled_list_actions_v1
from appgenesis.services.own_records_view import keep_answer, own_records_config, save_own_answer
from appgenesis.services.pending_records import apply_initial_value_v1
from appgenesis.services.process_field_rules import (
    _apply_auto_document_number_v1,
    _conditional_field_rule_met_v1,
    _is_negative_number_v1,
    _normalize_process_field_required,
    _normalize_process_field_size,
    _normalize_process_field_type,
    _normalize_process_quantity_rules,
    _normalize_rows_submission_v1,
    _parse_process_date_value,
    _record_state_from_status_value_v1,
    _record_status_label_v1,
    _resolve_process_section_fields,
    _submitted_process_field_value_v1,
)
from appgenesis.services.process_record_actions import Reason, record_action_reasons_v1
from appgenesis.services.process_records_service import (
    EmptyRecordError,
    create_process_record,
    delete_process_record,
    get_process_record,
    list_process_records,
    update_process_record,
)
from appgenesis.services.process_settings.multiply_link import (
    apply_multiply_quantity_link_v1,
    find_duplicate_unique_row_v1,
    multiply_quantity_blocked_message_v1,
    multiply_unique_duplicate_message_v1,
)
from appgenesis.services.profile import (
    get_hidden_process_targets_from_rules,
    get_readonly_process_targets_from_rules,
    parse_menu_process_quantity_values,
)
from appgenesis.services.scale_absences import mark_leader_saved, track_absence
from appgenesis.services.process_settings.additional_field_service import AUTO_FILL_INHERITED_V1
from appgenesis.services.system_fields import SYSTEM_FIELD_TYPES_V1
from appgenesis.services.unique_records import (
    SINGLE_SLOT_FIELDS_KEY,
    UNIQUE_FIELDS_KEY,
    has_duplicate_v1,
    is_slot_taken_v1,
    normalize_unique_fields_v1,
    unique_signature_v1,
)
from appgenesis.services.user_system import normalize_user_system_type_v1


# ###################################################################################
# (1) RESULTADO E CONTEXTO
# ###################################################################################
@dataclass(frozen=True)
class SaveResult:
    """Resultado de gravar: quem chama decide como o mostra (redirecionar no site, JSON no app)."""

    ok: bool
    message: str
    record_id: str = ""


def _refused(message: str) -> SaveResult:
    return SaveResult(False, message)


def _saved(message: str, record_id: Any) -> SaveResult:
    return SaveResult(True, message, str(record_id or ""))


@dataclass(frozen=True)
class SaveContext:
    """Menu, acao e campos da aba, ja reduzidos ao que esta pessoa pode gravar."""

    process_setting: dict[str, Any]
    layout: dict[str, Any]
    history_action: str
    quantity_rules: list[dict[str, Any]]
    # Com os campos dos grupos Multiplicar; `section_field_keys` vem sem eles.
    section_field_keys_for_rules: list[str]
    section_field_keys: list[str]


# ###################################################################################
# (2) ACESSO AO MENU, A ABA E A ACAO
# ###################################################################################
def required_action_v1(history_action: str) -> str:
    """Permissao exigida no menu: eliminar (delete), editar (update / estado) ou criar (novo registo)."""
    return {"delete": "eliminar", "update": "editar", "toggle_status": "editar"}.get(history_action, "criar")


def prepare_process_save_v1(
    session: Session,
    *,
    process_setting: dict[str, Any],
    menu_key: str,
    section_key: str,
    view_section_key: str,
    history_action: str,
    entity_id: int | None,
    user_id: int,
) -> SaveContext | SaveResult:
    """Regras da funcao, abas sem acesso, acoes desligadas e campos da aba. Recusa -> SaveResult."""
    # Campos ocultos por funcao: regras da funcao do utilizador valem so para ele (e para a limpeza).
    process_setting = with_function_hide_rules_v1(
        process_setting,
        function_hide_rules_by_menu_v1(session, entity_id=entity_id, user_id=user_id).get(menu_key, []),
    )
    quantity_rules = _normalize_process_quantity_rules(process_setting.get("process_quantity_fields"))
    layout = resolve_dynamic_process_layout_config(
        menu_key,
        str(process_setting.get("label") or menu_key),
        process_setting.get("menu_config")
        if isinstance(process_setting.get("menu_config"), dict)
        else process_setting,
        visible_field_rows=process_setting.get("process_visible_field_rows"),
        field_options=process_setting.get("process_field_options"),
    )
    if history_action not in {"", "create", "update", "delete", "toggle_status"}:
        history_action = "create"
    if not layout.get("uses_record_history"):
        history_action = "create"

    hidden_tabs = hidden_tab_keys_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    if section_key.strip().lower() in hidden_tabs:
        return _refused("Sem acesso a esta aba.")
    # Acoes desligadas no processo (por aba): "copiar" e um novo registo, so se esconde no ecra.
    list_action = {"delete": "eliminar", "update": "editar"}.get(history_action)
    if list_action and list_action in disabled_list_actions_v1(
        process_setting.get("menu_config"), section_key, view_section_key or section_key
    ):
        return _refused("Ação desligada neste processo.")
    section_field_keys_for_rules = _resolve_process_section_fields(
        [
            row for row in (process_setting.get("process_visible_field_rows") or [])
            if str(row.get("header_key") or "").strip().lower() not in hidden_tabs
        ],
        section_key,
    )
    repeated_field_keys = {key for rule in quantity_rules for key in rule.get("repeated_field_keys", [])}
    section_field_keys = [key for key in section_field_keys_for_rules if key not in repeated_field_keys]
    if not section_field_keys:
        return _refused("Sem campos configurados para esta aba.")
    return SaveContext(
        process_setting=process_setting,
        layout=layout,
        history_action=history_action,
        quantity_rules=quantity_rules,
        section_field_keys_for_rules=section_field_keys_for_rules,
        section_field_keys=section_field_keys,
    )


# ###################################################################################
# (3) QUEM GRAVA
# ###################################################################################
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
    session: Session, *, action: str, entity_id: int, user_id: int, menu_key: str, record: dict[str, Any],
    active_deletable: bool = False,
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
        active_deletable=active_deletable,
    )


# ###################################################################################
# (4) VISTAS COM GRAVACAO PROPRIA
# ###################################################################################
def _save_equipa_v1(
    *,
    session: Session,
    submitted: Any,
    process_setting: dict[str, Any],
    menu_key: str,
    history_action: str,
    record_id: str,
    entity_id: int,
    user_id: int,
) -> SaveResult:
    """Equipa: só se altera a função no departamento e a escala, e só da equipa de quem grava."""

    if history_action != "update":
        return _refused("Aqui só se alteram a função no departamento e a escala.")
    rules, fields = process_setting.get("process_quantity_fields"), process_setting.get("process_additional_fields")
    levels = object_field_levels_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    editable = editable_fields(rules, fields, levels)
    if not editable:
        return _refused("Sem permissão para alterar a função no departamento.")
    payload = submitted.get("process_quantity_payload__" + team_rule(rules, fields)["key"])
    try:
        found = update_team_member(
            session, entity_id=entity_id, viewer_user_id=user_id, record_id=record_id, payload=payload,
            editable=editable,
        )
    except PermissionError:
        return _refused("Só o líder do departamento pode alterar estes dados.")
    except ValueError as exc:
        return _refused(str(exc))
    if not found:
        return _refused("Registo não encontrado.")
    session.commit()
    return _saved("Registo atualizado com sucesso.", record_id)


def _save_own_answer_v1(
    *,
    session: Session,
    submitted: Any,
    menu_config: dict[str, Any],
    menu_key: str,
    history_action: str,
    record_id: str,
    entity_id: int,
    user_id: int,
) -> SaveResult:
    """Vista "os meus registos": só se grava a resposta, e só num registo de quem responde."""

    answer_key = own_records_config(menu_config)["answer"]
    levels = object_field_levels_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    if history_action != "update" or (levels is not None and not levels.get(answer_key)):
        return _refused("Aqui só pode responder às suas escalas.")
    try:
        found = save_own_answer(
            session, entity_id=entity_id, menu_config=menu_config, viewer_user_id=user_id, record_id=record_id,
            answer=submitted.get(f"process_field__{answer_key}"),
        )
    except ValueError as exc:
        return _refused(str(exc))
    if not found:
        return _refused("Registo não encontrado.")
    session.commit()
    return _saved("Resposta guardada com sucesso.", record_id)


# ###################################################################################
# (5) GRAVAR O REGISTO
# ###################################################################################
def save_process_record_v1(
    *,
    session: Session,
    submitted: Any,
    **kwargs: Any,
) -> SaveResult:
    """Grava e, se correu bem, avisa por push quem ganhou pendência (Para resolver / Aguardando confirmação)."""
    result = _save_process_record_core(session=session, submitted=submitted, **kwargs)
    if result.ok:
        # Import local: o módulo de push importa o Início, que importa este serviço.
        from appgenesis.services.mobile_push_pendencias import notify_pendencias_seguro

        notify_pendencias_seguro(session, kwargs["entity_id"])
    return result


def _save_process_record_core(
    *,
    session: Session,
    submitted: Any,
    process_setting: dict[str, Any],
    menu_key: str,
    section_key: str,
    section_field_keys: list[str],
    history_action: str,
    record_id: str,
    entity_id: int,
    user_id: int,
    menu_settings: Any = (),
    view_section_key: str = "",
) -> SaveResult:
    """Criar, editar, mudar estado ou eliminar um registo de processo partilhado por entidade.

    `submitted` e o formulario do site ou um dicionario com os mesmos nomes (process_field__<campo>,
    process_quantity_payload__<regra>, process_state, history_record_state).
    Quem chama valida antes a permissao no menu e usa os campos de prepare_process_save_v1.
    """
    if is_equipa_view(menu_key):
        return _save_equipa_v1(
            session=session,
            submitted=submitted,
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
            submitted=submitted,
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
            return _refused("Registo não encontrado.")
    # Acao desligada no processo: a aba do registo manda, mesmo que o pedido indique outra.
    list_action = {"delete": "eliminar", "update": "editar"}.get(history_action)
    if list_action and record_id:
        record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        if record and list_action in disabled_list_actions_v1(process_setting.get("menu_config"), record.get("section_key")):
            return _refused("Ação desligada neste processo.")
    # Eliminar: motivos do servico E2 (registo de outro, registo ativo). Editar: regra antiga.
    active_deletable = False
    if history_action == "delete" and record_id:
        delete_record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        if delete_record:
            active_deletable = deletable_while_active_v1(
                process_setting.get("menu_config"), delete_record.get("values") or {}
            )
            codes = {reason.code for reason in _record_action_reasons_v1(
                session, action="eliminar", entity_id=entity_id, user_id=user_id, menu_key=menu_key, record=delete_record,
                active_deletable=active_deletable,
            )}
            if "REGISTO_DE_OUTRO" in codes:
                return _refused("Registo não encontrado.")
            if "REGISTO_ATIVO" in codes:
                return _refused("Só se eliminam registos inativos.")
    # Condicao "Registo do utilizador" (E2): editar/mudar estado so o que o proprio criou.
    if history_action in {"update", "toggle_status"} and record_id:
        edit_record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        if edit_record and any(
            reason.code == "REGISTO_DE_OUTRO"
            for reason in _record_action_reasons_v1(
                session, action="editar", entity_id=entity_id, user_id=user_id, menu_key=menu_key, record=edit_record,
            )
        ):
            return _refused("Registo não encontrado.")
    # Eliminar nao le campos do formulario; a permissao "eliminar" e validada na rota.
    if history_action == "delete":
        # Contactos nao tem linhas em process_records: o servico devolve False.
        deleted = delete_process_record(
            session, entity_id=entity_id, menu_key=menu_key, record_id=record_id, allow_active=active_deletable
        )
        if not deleted:
            return _refused("Só se eliminam registos inativos.")
        session.commit()
        return _saved("Registo eliminado com sucesso.", record_id)
    field_meta_by_key = {
        str(option.get("key") or "").strip().lower(): option
        for option in (process_setting.get("process_field_options") or [])
        if isinstance(option, dict)
    }
    status_field_key = str(process_setting.get("process_record_status_field_key") or "").strip().lower()
    values: dict[str, str] = {}
    missing_labels: list[str] = []
    # Objeto de autorizacao: campos so de visualizar (Alterar desligado) nao podem mudar.
    # Objeto por aba: a aba do formulario (consulta ou secao) decide que campos o perfil concede.
    object_tab = str(view_section_key or section_key or "").strip().lower() or None
    object_levels = object_field_levels_v1(
        session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, tab=object_tab,
    )
    readonly_object_keys = {key for key, can_edit in (object_levels or {}).items() if not can_edit}
    stored_values: dict[str, Any] = {}
    stored_record: dict[str, Any] | None = None
    if history_action in {"update", "toggle_status"} and record_id:
        stored_record = get_process_record(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
        stored_values = (stored_record or {}).get("values") or {}
    # Regra "so leitura" (Campos subsequentes): cumprida no gravado e no enviado, o campo mantem o valor gravado.
    submitted_values_for_rules = {
        key: _submitted_process_field_value_v1(
            submitted,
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
        # Herdado: o servidor nao inventa valor ao criar, so nao deixa mudar o gravado.
        filled_by_server = auto_fill_kind not in {"", AUTO_FILL_INHERITED_V1}
        # Campo fora do Objeto do perfil nao esta no formulario: mantem o gravado e nunca e obrigatorio.
        if object_levels is not None and field_key not in object_levels and not filled_by_server:
            stored_hidden_value = str(stored_values.get(field_key) or "")
            if stored_hidden_value:
                values[field_key] = stored_hidden_value
            continue
        raw_value = _submitted_process_field_value_v1(submitted, f"process_field__{field_key}", field_type)
        # Preenchido pelo servidor, sempre so leitura (sem opcao de editar).
        auto_fill_locked = bool(auto_fill_kind)
        if auto_fill_kind == "utilizador_logado" and (auto_fill_locked or not raw_value):
            raw_value = _logged_user_full_name_v1(session, user_id)
        if auto_fill_kind == "entidade_logada" and (auto_fill_locked or not raw_value):
            raw_value = _logged_entity_number_v1(session, entity_id)
        # Editar nao troca quem criou: o valor automatico gravado mantem-se.
        if auto_fill_locked and stored_values.get(field_key):
            raw_value = str(stored_values[field_key])
        if field_key in readonly_object_keys and not filled_by_server:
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
        if editable_rule and not _conditional_field_rule_met_v1(editable_rule, submitted):
            # Campo nao editavel nesta situacao: nao grava valor.
            continue
        required_rule = meta.get("required_when")
        if required_rule:
            is_required_now = _conditional_field_rule_met_v1(required_rule, submitted)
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

    # Ativar/inativar nao grava campos do formulario: nao ha alteracao a recusar.
    if blocked_labels and history_action != "toggle_status":
        return _refused(f"Sem permissão para alterar: {', '.join(blocked_labels)}.")
    if negative_labels:
        return _refused(f"Valor negativo não permitido: {', '.join(negative_labels)}.")
    if calendar_labels:
        return _refused(f"Data fora dos dias de trabalho da entidade: {', '.join(calendar_labels)}.")

    # Criar ou passar um registo para um departamento onde nao tem a funcao: recusado.
    if department_scope and not missing_labels and history_action != "toggle_status" and not department_scope.allows(
        values, stored_record.get("created_by_user_id") if stored_record else user_id
    ):
        return _refused("O seu perfil só permite registos dos departamentos onde tem esta função.")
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
            return _refused(
                f"A pessoa escolhida não serve no departamento do registo: {', '.join(people_labels)}."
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
            return _refused(
                f"A opção escolhida não existe no departamento do registo: {', '.join(role_labels)}."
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
            return _refused(
                (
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
            str(submitted.get(f"process_quantity_payload__{rule_key}") or "").strip()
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
            return _refused(
                multiply_unique_duplicate_message_v1(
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
                return _refused(
                    multiply_quantity_blocked_message_v1(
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
        new_state = _record_state_from_status_value_v1(submitted.get("process_state"))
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

    def _duplicate_refusal(final_values: dict[str, Any], final_state: str) -> SaveResult | None:
        if final_state == "inativo":
            return None
        # Sem mexer nos campos da regra, um duplicado antigo continua a poder ser editado.
        was_active = stored_record and str(stored_record.get("state") or "").strip().lower() != "inativo"
        unique_keys, slot_keys = (
            [] if was_active and unique_signature_v1(keys, final_values) == unique_signature_v1(keys, stored_values) else keys
            for keys in (unique_field_keys, slot_field_keys)
        )
        has_sharing = bool(((process_setting.get("menu_config") or {}).get("auto_scale") or {}).get("sharing"))
        if not unique_keys and not slot_keys and not has_sharing:
            return None
        # shortcut: sem indice unico na BD; dois pedidos no mesmo instante podem passar os dois.
        own_id = record_id if stored_record else ""
        records = list_process_records(session, entity_id=entity_id, menu_key=menu_key, state="ativo")
        # Escala: a mesma pessoa em dois lugares no mesmo dia, so se as funcoes o permitirem.
        conflict = sharing_conflict_v1(
            session, entity_id=entity_id, menu_config=process_setting.get("menu_config"), values=final_values,
            stored_values=stored_values if was_active else {}, records=records, record_id=own_id,
        )
        if has_duplicate_v1(unique_keys, final_values, records, own_id):
            return _refused(f"Já existe um registo com os mesmos dados: {_rule_labels(unique_keys)}.")
        hidden_keys = get_hidden_process_targets_from_rules(
            process_setting.get("process_subsequent_fields"), final_values
        )
        if slot_keys and is_slot_taken_v1(slot_keys, final_values, records, own_id, hidden_keys):
            return _refused(f"Esta vaga já está ocupada por outro registo: {_rule_labels(slot_keys)}.")
        return _refused(conflict) if conflict else None

    if history_action in {"update", "toggle_status"}:
        if not record_id:
            return _refused("Registo não identificado.")
        if history_action == "toggle_status":
            if not can_change_state:
                return _refused("Sem permissão para alterar o estado.")
            requested_state = str(submitted.get("history_record_state") or "").strip().lower()
            if requested_state == "ativo" and (stored_record or {}).get("expired"):
                return _refused("A data já passou: altere a data para reativar.")
            duplicate = _duplicate_refusal(stored_values, requested_state)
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
                return _refused("Só o líder do departamento pode alterar estes departamentos.")
            except ValueError as exc:
                return _refused(str(exc))
        else:
            if missing_labels:
                return _refused(f"Preencha: {', '.join(missing_labels)}.")
            duplicate = _duplicate_refusal(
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
                return _refused("Só o líder do departamento pode alterar estes departamentos.")
            except ValueError as exc:
                return _refused(str(exc))
        if not changed:
            return _refused("Registo não encontrado.")
        mark_leader_saved(
            session, entity_id=entity_id, menu_key=menu_key, record_id=record_id, user_id=user_id,
            menu_settings=menu_settings,
        )
        try:
            draft_message = sync_draft(session, **draft_context, record_id=record_id, user_id=user_id)
        except ValueError as exc:
            session.rollback()
            return _refused(str(exc))
        session.commit()
        return _saved(draft_message or absence_message or "Registo atualizado com sucesso.", record_id)

    if is_contactos_view(menu_key):
        return _refused("Contactos é só de exibição: a pessoa entra por conta ou convite.")
    if missing_labels:
        return _refused(f"Preencha: {', '.join(missing_labels)}.")
    duplicate = _duplicate_refusal(values, new_state or "ativo")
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
    except (ScaleConfigError, EmptyRecordError) as exc:
        session.rollback()
        return _refused(str(exc))
    session.commit()
    return _saved(draft_message or absence_message or "Registo criado com sucesso.", created_id)
