from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.admin_subprocesses.registry import list_admin_subprocess_configs
from appgenesis.admin_subprocesses.rotulos import load_rotulos_v1, rotulos_editor_v1
from appgenesis.services.phone_country import list_phone_country_options
from appgenesis.services.contactos_view import CONTACTOS_VIEW_MENU_KEY, hide_department_block_without_edit_v1, mark_contactos_readonly_fields
from appgenesis.services.equipa_view import EQUIPA_MENU_KEY, mark_equipa_readonly_fields
from appgenesis.services.own_records_view import list_own_records, mark_answer_fields, own_records_config
from appgenesis.services.scale_absences import mark_absences
from appgenesis.services.scale_simulate import mark_refused_simulate
from appgenesis.services.dados_organizativos import (
    entity_work_days_v1,
    get_dados_organizativos_v1,
    grupos_ordenados_v1,
    grupos_visiveis_ordenados_v1,
    load_dados_empresa_config_v1,
)
from appgenesis.services.function_hidden_rules import function_hide_rules_by_menu_v1
from appgenesis.services.process_settings.additional_field_service import AUTO_FILL_INHERITED_V1
from appgenesis.services.system_fields import apply_system_fields_v1
from appgenesis.services.contactos_view import admin_storage_key
from appgenesis.services.access_filter import (
    object_field_levels_v1,
    object_field_scopes_v1,
    hidden_tab_keys_v1,
    hide_process_tabs_v1,
    HIDDEN_INACTIVE_RECORDS_KEY_V1,
    sees_all_menus_v1,
    apply_access_filter_to_menu_keys_v1,
    resolve_allowed_menu_keys_v1,
)
from appgenesis.services.department_memberships import (
    DEPARTMENT_ROLES_LIST_SOURCE,
    build_department_rule_items,
    list_department_member_options,
    list_member_department_rows,
    list_department_roles,
    split_department_rule_keys,
)
from appgenesis.services.profile import PERSONAL_GENDER_OPTIONS
from appgenesis.config.settings import settings
from appgenesis.models.entity_scoped import EntityMember, EntityUser
from appgenesis.services.entity_scoped_sync import resolve_profile_entity_id
from appgenesis.models import Department, Entity, Member, MemberEntity, MemberEntityStatus, User, UserAccountStatus
from appgenesis.menu_settings import (
    MENU_CONFIG_SIDEBAR_SECTIONS_KEY,
    MENU_MEU_PERFIL_FIELD_LABELS,
    MENU_MEU_PERFIL_FIELD_OPTIONS,
    MENU_MEU_PERFIL_FIELDS_DEFAULT,
    MENU_MEU_PERFIL_KEY,
    get_sidebar_menu_settings,
    get_visible_sidebar_menu_keys,
    normalize_sidebar_sections,
    resolve_menu_key_alias,
)
from appgenesis.services.sidebar_section_ownership import (
    filter_sections_for_entity,
    get_section_owner_map,
    resolve_entity_number_v1,
)
from appgenesis.services.user_entity_scope import (
    get_actor_primary_entity_v1,
    get_entities_for_user_edit_form_v1,
    get_legacy_entities_for_admin_form_v1,
)
from appgenesis.services.module_menus import drop_inactive_module_rows_v1, drop_unavailable_module_menus_v1
from appgenesis.services.permissions import get_user_entity_permissions, linked_entity_profile_scope_v1
from appgenesis.services.user_status import (
    is_user_account_status_active_v1,
    is_user_account_status_inactive_v1,
    normalize_user_account_status_v1,
    user_account_status_label_pt_v1,
)
from appgenesis.services.system_profiles import load_system_profile_options_v1, system_profile_labels_v1
from appgenesis.services.user_system import (
    get_user_system_type_label_v1,
    normalize_user_system_type_v1,
)
from appgenesis.services.profile import (
    read_entity_profile_fields,
    build_menu_process_records_storage_key,
    build_menu_process_field_storage_key,
    build_menu_process_quantity_storage_key,
    get_menu_process_quantity_repeated_field_keys,
    is_meu_perfil_builtin_duplicate_field,
    resolve_meu_perfil_builtin_duplicate_field_key,
    resolve_field_list_options_v1,
    parse_menu_process_records,
    parse_menu_process_quantity_values,
)
from appgenesis.domains.meu_perfil.visibility import apply_meu_perfil_subsequent_visibility_v2



from appgenesis.services.access_filter import record_scope_for_menu_v1
from appgenesis.services.auto_scale.drafts import draft_role_field_keys
from appgenesis.services.department_people import (
    is_record_people_field_v1,
    is_record_role_field_v1,
    list_department_people_options,
    list_department_role_options,
    record_people_field_keys_v1,
)
from appgenesis.services.department_record_scope import (
    is_department_field_v1,
    DEPARTMENT_RECORD_SCOPE_V1,
    department_field_keys_v1,
    load_department_record_scope_v1,
)
from appgenesis.services.process_records_service import (
    uses_entity_records_v1,
    list_process_records,
)

def _serialize_resolved_list_option_labels_v1(
    resolved_options: list[dict[str, str]] | None,
) -> list[str]:
    if not isinstance(resolved_options, list):
        return []
    return [
        clean_label
        for clean_label in [
            str(
                (raw_option or {}).get("label")
                or (raw_option or {}).get("value")
                or ""
            ).strip()
            for raw_option in resolved_options
            if isinstance(raw_option, dict)
        ]
        if clean_label
    ]


def _active_department_options_v1(session: Session, entity_id: int | None) -> list[dict[str, str]]:
    if not entity_id:
        return []
    names = session.execute(
        select(Department.name)
        .where(Department.entity_id == int(entity_id), Department.is_active.is_(True))
        .order_by(Department.name)
    ).scalars().all()
    return [
        {"value": str(name).strip(), "label": str(name).strip(), "status": "active"}
        for name in names
        if str(name or "").strip()
    ]


def _user_department_options_v1(
    options: list[dict[str, str]],
    own_values: dict[str, str],
    *,
    sees_all: bool,
    member_department_names: list[str] | None = None,
) -> list[dict[str, str]]:
    """Fonte "Departamentos do utilizador": os em que serve (Contactos) e os de Meus dados; quem ve todos os menus ve todos."""
    if sees_all:
        return options
    # O administrador atribui o departamento em Contactos (chave propria); senao vale o de Meus dados.
    values = own_values or {}
    stored = values.get(admin_storage_key("custom_departamento")) or values.get("custom_departamento")
    own = {name.strip().casefold() for name in str(stored or "").split(",")}
    own |= {str(name or "").strip().casefold() for name in (member_department_names or [])}
    return [option for option in options if option["value"].casefold() in own]


def _record_value_options_v1(
    session: Session,
    entity_id: int,
    menu_key: str,
    field_key: str,
    extra_field_key: str = "",
    url_field_key: str = "",
    lyrics_field_key: str = "",
) -> list[dict[str, str]]:
    # Opcoes de uma lista = valores distintos de um campo nos registos de outro processo (A-Z).
    # extra_field_key: outro campo do mesmo registo, levado junto (ex.: Autor = Versao da musica).
    # url_field_key: link do registo, usado pelo icone de video da linha.
    # lyrics_field_key: letra do registo, mostrada em modo leitura pelo icone de nota da linha.
    rows = list_process_records(session, entity_id=entity_id, menu_key=menu_key)
    extra_by_value: dict[str, str] = {}
    url_by_value: dict[str, str] = {}
    lyrics_by_value: dict[str, str] = {}
    for row in rows:
        row_values = row.get("values") or {}
        value = str(row_values.get(field_key) or "").strip()
        if value and value not in extra_by_value:
            extra_by_value[value] = str(row_values.get(extra_field_key) or "").strip() if extra_field_key else ""
            url_by_value[value] = str(row_values.get(url_field_key) or "").strip() if url_field_key else ""
            lyrics_by_value[value] = str(row_values.get(lyrics_field_key) or "") if lyrics_field_key else ""
    return [
        {
            "value": value,
            "label": value,
            "status": "active",
            "extra": extra_by_value[value],
            "url": url_by_value[value],
            "lyrics": lyrics_by_value[value],
        }
        for value in sorted(extra_by_value, key=str.casefold)
    ]


def _decorate_sidebar_list_field_options_v1(
    *,
    sidebar_menu_settings: list[dict[str, Any]],
    visible_sidebar_menu_keys: set[str],
    menu_process_history_map: dict[str, list[dict[str, Any]]],
    selected_entity_id: int | None,
    department_options: list[dict[str, str]] | None = None,
    session: Session | None = None,
    own_record_values: dict[str, str] | None = None,
    user_department_options: list[dict[str, str]] | None = None,
    department_member_options: list[dict[str, Any]] | None = None,
    departments_by_menu: dict[str, frozenset[str]] | None = None,
) -> None:
    department_roles: dict[str, list[str]] | None = None

    def _in_scope(options: list[dict[str, str]] | None, menu_key: str) -> list[dict[str, str]] | None:
        # Condicao por departamento: o formulario so oferece os departamentos que o servidor aceita.
        allowed = (departments_by_menu or {}).get(menu_key)
        if allowed is None:
            return options
        return [option for option in options or [] if str(option.get("value") or "").strip().casefold() in allowed]

    def _record_department_options(menu_key: str, list_options: Any) -> list[dict[str, str]]:
        # Pessoas ou cargos para um registo: so para quem ve o menu e so dos departamentos que o servidor aceita.
        if session is None or selected_entity_id is None or menu_key not in visible_sidebar_menu_keys:
            return []
        return list_options(
            session, entity_id=int(selected_entity_id), departments=(departments_by_menu or {}).get(menu_key)
        )

    for sidebar_item in sidebar_menu_settings:
        if not isinstance(sidebar_item, dict):
            continue

        menu_key = resolve_menu_key_alias(sidebar_item.get("key"))
        if not menu_key:
            continue

        for collection_key in ("process_additional_fields", "process_field_options"):
            raw_fields = sidebar_item.get(collection_key)
            if not isinstance(raw_fields, list):
                continue

            decorated_fields: list[dict[str, Any]] = []
            for raw_field in raw_fields:
                if not isinstance(raw_field, dict):
                    continue

                field_definition = dict(raw_field)
                field_type = str(
                    field_definition.get("field_type") or field_definition.get("type") or ""
                ).strip().lower()

                if field_type == "rows" and session is not None and selected_entity_id is not None:
                    decorated_row_fields: list[dict[str, Any]] = []
                    for raw_row_field in field_definition.get("row_fields") or []:
                        row_field = dict(raw_row_field)
                        options_menu_key = str(row_field.get("options_menu_key") or "").strip().lower()
                        options_field_key = str(row_field.get("options_field_key") or "").strip().lower()
                        options_extra_key = str(row_field.get("options_extra_field_key") or "").strip().lower()
                        options_url_key = str(row_field.get("options_url_field_key") or "").strip().lower()
                        options_lyrics_key = str(row_field.get("options_lyrics_field_key") or "").strip().lower()
                        if options_menu_key and options_field_key:
                            row_field["list_options"] = _record_value_options_v1(
                                session,
                                selected_entity_id,
                                options_menu_key,
                                options_field_key,
                                options_extra_key,
                                options_url_key,
                                options_lyrics_key,
                            )
                        decorated_row_fields.append(row_field)
                    field_definition["row_fields"] = decorated_row_fields

                if field_type == "list":
                    has_records = uses_entity_records_v1(menu_key, sidebar_item.get("menu_config"))
                    is_record_people = has_records and is_record_people_field_v1(field_definition, sidebar_item)
                    is_record_role = has_records and is_record_role_field_v1(field_definition, sidebar_item)
                    if is_record_people or is_record_role:
                        # O formulario filtra as opcoes pelo departamento escolhido nestes campos.
                        field_definition["department_field_keys"] = sorted(department_field_keys_v1(sidebar_item))
                    if is_record_people:
                        # Rascunho da escala: e pela funcao da linha.
                        field_definition["role_field_keys"] = draft_role_field_keys(
                            menu_key, sidebar_item.get("menu_config"), sidebar_menu_settings
                        )
                    if is_record_role:
                        # E pelos cargos da pessoa escolhida nestes campos.
                        field_definition["person_field_keys"] = record_people_field_keys_v1(sidebar_item)
                    resolved_options = resolve_field_list_options_v1(
                        active_entity_id=selected_entity_id,
                        current_menu_key=menu_key,
                        field_definition=field_definition,
                        sidebar_menu_settings=sidebar_menu_settings,
                        visible_sidebar_menu_keys=visible_sidebar_menu_keys,
                        menu_process_history_map=menu_process_history_map,
                        department_options=_in_scope(department_options, menu_key),
                        own_record_values=own_record_values,
                        user_department_options=_in_scope(user_department_options, menu_key),
                        department_member_options=(
                            _record_department_options(menu_key, list_department_people_options)
                            if is_record_people
                            else department_member_options
                        ),
                    )
                    if is_record_role:
                        resolved_options = _record_department_options(menu_key, list_department_role_options)
                    if (
                        str(field_definition.get("auto_fill") or "").strip().lower() == AUTO_FILL_INHERITED_V1
                        and is_department_field_v1(field_definition)
                    ):
                        resolved_options = _in_scope(resolved_options, menu_key)
                    field_definition["resolved_list_options"] = [
                        dict(option)
                        for option in resolved_options
                    ]
                    field_definition["list_options"] = _serialize_resolved_list_option_labels_v1(
                        resolved_options
                    )
                    if (
                        is_record_role
                        or str(field_definition.get("list_source_type") or "").strip().lower() == "department_members"
                    ):
                        # Opcoes com id (value) e departamentos (filtro por linha no editor de Meus dados).
                        field_definition["list_option_items"] = [
                            {
                                "value": str(option.get("value") or ""),
                                "label": str(option.get("label") or option.get("value") or ""),
                                "departments": str(option.get("departments") or ""),
                                **({"positions": option.get("positions") or {}} if is_record_people else {}),
                            }
                            for option in resolved_options
                        ]
                    if (
                        str(field_definition.get("list_source_type") or "").strip().lower() == DEPARTMENT_ROLES_LIST_SOURCE
                        and not is_record_role
                        and session is not None
                        and selected_entity_id is not None
                    ):
                        if department_roles is None:
                            department_roles = list_department_roles(session, entity_id=int(selected_entity_id))
                        # Cargos por departamento: o formulario mostra so os do departamento da linha.
                        field_definition["department_role_options"] = department_roles

                decorated_fields.append(field_definition)

            sidebar_item[collection_key] = decorated_fields


def _resolve_actor_page_context(
    session: Session,
    actor_user_id: int | None,
    actor_login_email: str,
    selected_entity_id: int | None,
) -> dict[str, Any]:
    permissions = {
        "is_admin": False,
        "has_owner_membership": False,
        "can_manage_all_entities": False,
        "can_manage_tenant_structure": False,
        "can_create_legacy_entities": False,
        "can_create_legacy_admin_users": False,
        "selected_entity_id": selected_entity_id,
        "allowed_entity_ids": set(),
        "allowed_structure_entity_ids": set(),
        "allowed_data_entity_ids": set(),
    }
    # Sem ator: escopo vazio (falha fechada), nunca "todas as entidades".
    allowed_entity_ids: set[int] = set()
    if actor_user_id is not None:
        permissions = get_user_entity_permissions(
            session,
            actor_user_id,
            actor_login_email,
            selected_entity_id,
        )
        allowed_entity_ids = set(permissions["allowed_entity_ids"])
        selected_entity_id = permissions["selected_entity_id"]
    current_user_is_admin = bool(permissions["is_admin"])

    actor_entity_id: int | None = None
    actor_entity_name = ""
    actor_entity_number = None
    entities_for_user_form: list[dict[str, Any]] = []
    entities_for_user_edit_form: list[dict[str, Any]] = []
    legacy_entities_for_admin_form: list[dict[str, Any]] = []
    can_select_user_entity = bool(permissions.get("can_manage_tenant_structure", permissions.get("can_manage_all_entities", False)))
    if actor_user_id is not None:
        actor_primary_entity = get_actor_primary_entity_v1(session, actor_user_id)
        if actor_primary_entity is not None:
            actor_entity_id = actor_primary_entity["id"]
            actor_entity_name = actor_primary_entity["name"]
            actor_entity_number = actor_primary_entity["entity_number"]
        if can_select_user_entity:
            entities_for_user_form = get_entities_for_user_edit_form_v1(session, permissions)
            legacy_entities_for_admin_form = get_legacy_entities_for_admin_form_v1(session)
        entities_for_user_edit_form = get_entities_for_user_edit_form_v1(session, permissions)

    current_entity_scope = ""
    if selected_entity_id is not None:
        # session.get usa o identity map: a entidade já foi lida por get_user_entity_permissions no mesmo pedido.
        selected_entity = session.get(Entity, selected_entity_id)
        raw_entity_scope = selected_entity.profile_scope if selected_entity is not None else None
        current_entity_scope = str(raw_entity_scope or "").strip().lower()

    return {
        "permissions": permissions,
        "allowed_entity_ids": allowed_entity_ids,
        "selected_entity_id": selected_entity_id,
        "current_user_is_admin": current_user_is_admin,
        "current_entity_scope": current_entity_scope,
        "actor_entity_id": actor_entity_id,
        "actor_entity_name": actor_entity_name,
        "actor_entity_number": actor_entity_number,
        "can_select_user_entity": can_select_user_entity,
        "entities_for_user_form": entities_for_user_form,
        "entities_for_user_edit_form": entities_for_user_edit_form,
        "legacy_entities_for_admin_form": legacy_entities_for_admin_form,
    }


def _resolve_sidebar_menu_context(
    session: Session,
    current_user_is_admin: bool,
    current_entity_scope: str,
    selected_entity_id: int | None = None,
) -> dict[str, Any]:
    sidebar_menu_settings = drop_inactive_module_rows_v1(
        session,
        get_sidebar_menu_settings(session, active_entity_id=selected_entity_id),
        entity_id=selected_entity_id,
        entity_scope=current_entity_scope,
    )
    active_menu_rows = [
        row for row in sidebar_menu_settings
        if row.get("is_active") and not row.get("is_deleted")
    ]
    inactive_menu_rows = [
        row for row in sidebar_menu_settings
        if not row.get("is_active")
    ]
    visible_sidebar_menu_keys = get_visible_sidebar_menu_keys(
        sidebar_menu_settings,
        current_user_is_admin=current_user_is_admin,
        current_entity_scope=current_entity_scope,
    )
    administrativo_menu = next(
        (
            row
            for row in sidebar_menu_settings
            if str(row.get("key") or "").strip().lower() == "administrativo"
        ),
        None,
    )
    administrativo_menu_config = (administrativo_menu or {}).get("menu_config", {}) or {}
    sidebar_section_options = normalize_sidebar_sections(
        administrativo_menu_config.get(MENU_CONFIG_SIDEBAR_SECTIONS_KEY)
    )
    # Sessoes criadas por legado so aparecem para a entidade que as criou.
    sidebar_section_options = filter_sections_for_entity(
        sidebar_section_options,
        get_section_owner_map(administrativo_menu_config),
        resolve_entity_number_v1(session, selected_entity_id),
    )
    return {
        "sidebar_menu_settings": sidebar_menu_settings,
        "active_menu_rows": active_menu_rows,
        "inactive_menu_rows": inactive_menu_rows,
        "visible_sidebar_menu_keys": visible_sidebar_menu_keys,
        "sidebar_section_options": sidebar_section_options,
    }


def _resolve_actor_menu_process_maps(
    session: Session,
    actor_user_id: int | None,
    sidebar_menu_settings: list[dict[str, Any]],
    visible_sidebar_menu_keys: list[str],
    selected_entity_id: int | None,
) -> dict[str, Any]:
    actor_profile_fields: dict[str, str] = {}
    if actor_user_id is not None:
        # Dados da pessoa na entidade selecionada (entity_members).
        actor_legacy_member_id = session.scalar(
            select(User.member_id).where(User.id == actor_user_id).limit(1)
        )
        actor_entity_id = (
            resolve_profile_entity_id(session, int(actor_legacy_member_id), selected_entity_id)
            if actor_legacy_member_id is not None
            else None
        )
        actor_entity_member = (
            session.scalar(
                select(EntityMember).where(
                    EntityMember.entity_id == int(actor_entity_id),
                    EntityMember.legacy_member_id == int(actor_legacy_member_id),
                )
            )
            if actor_entity_id is not None
            else None
        )
        # Fonte unica: so a pessoa nesta entidade; sem linha, nada (nunca a linha global members).
        actor_profile_fields = read_entity_profile_fields(actor_entity_member)
    menu_process_values_map: dict[str, dict[str, str]] = {}
    menu_process_history_map: dict[str, list[dict[str, Any]]] = {}
    menu_process_quantity_values_map: dict[str, dict[str, list[dict[str, str]]]] = {}
    departments_by_menu: dict[str, frozenset[str]] = {}
    for sidebar_item in sidebar_menu_settings:
        menu_key = resolve_menu_key_alias(sidebar_item.get("key"))
        if not menu_key or menu_key in {"home", "perfil", "administrativo"}:
            continue
        visible_rows = (
            sidebar_item.get("process_visible_field_rows")
            if isinstance(sidebar_item.get("process_visible_field_rows"), list)
            else []
        )
        menu_values: dict[str, str] = {}
        for raw_row in visible_rows:
            if not isinstance(raw_row, dict):
                continue
            field_key = str(raw_row.get("field_key") or "").strip().lower()
            if not field_key:
                continue
            storage_key = build_menu_process_field_storage_key(menu_key, field_key)
            if not storage_key:
                continue
            storage_value = actor_profile_fields.get(storage_key)
            if storage_value is None:
                continue
            menu_values[field_key] = storage_value
        if menu_values:
            menu_process_values_map[menu_key] = menu_values
        quantity_values_by_rule: dict[str, list[dict[str, str]]] = {}
        for quantity_rule in sidebar_item.get("process_quantity_fields") or []:
            if not isinstance(quantity_rule, dict):
                continue
            rule_key = str(quantity_rule.get("key") or "").strip().lower()
            if not rule_key:
                continue
            quantity_storage_key = build_menu_process_quantity_storage_key(menu_key, rule_key)
            if not quantity_storage_key:
                continue
            if quantity_rule.get("read_only_source") and actor_entity_id is not None:
                # Somente leitura: itens vindos de entity_department_memberships (1 linha por departamento).
                contract_keys, positions_field = split_department_rule_keys(
                    [str(key or "").strip().lower() for key in (quantity_rule.get("repeated_field_keys") or [])],
                    sidebar_item.get("process_additional_fields"),
                )
                quantity_values = build_department_rule_items(
                    session,
                    entity_id=int(actor_entity_id),
                    entity_member_id=int(actor_entity_member.id) if actor_entity_member is not None else None,
                    repeated_field_keys=contract_keys,
                    positions_field=positions_field,
                )
            else:
                quantity_values = parse_menu_process_quantity_values(
                    actor_profile_fields.get(quantity_storage_key)
                )
            if quantity_values:
                quantity_values_by_rule[rule_key] = quantity_values
        if quantity_values_by_rule:
            menu_process_quantity_values_map[menu_key] = quantity_values_by_rule
        if uses_entity_records_v1(menu_key, sidebar_item.get("menu_config")):
            # Processos partilhados por entidade (ex.: Agenda): registos na tabela process_records.
            if selected_entity_id is None:
                menu_history_rows = []
            elif own_records_config(sidebar_item.get("menu_config")):
                menu_history_rows = list_own_records(
                    session, entity_id=selected_entity_id, menu_config=sidebar_item["menu_config"],
                    viewer_user_id=actor_user_id,
                )
            else:
                menu_history_rows = list_process_records(
                    session, entity_id=selected_entity_id, menu_key=menu_key, viewer_user_id=actor_user_id
                )
            # Condicao do perfil: "Registo do utilizador" mostra so os registos criados pelo proprio utilizador.
            record_scope = record_scope_for_menu_v1(
                session, entity_id=selected_entity_id, user_id=actor_user_id, menu_key=menu_key
            )
            if record_scope == "proprio":
                menu_history_rows = [
                    row for row in menu_history_rows if row.get("created_by_user_id") == actor_user_id
                ]
            elif record_scope == DEPARTMENT_RECORD_SCOPE_V1 and menu_key != CONTACTOS_VIEW_MENU_KEY:
                # Condicao "Registos do departamento da funcao" (Contactos ja filtra em list_contactos).
                department_scope = load_department_record_scope_v1(
                    session,
                    entity_id=selected_entity_id,
                    user_id=actor_user_id,
                    menu_key=menu_key,
                    process_setting=sidebar_item,
                )
                departments_by_menu[menu_key] = department_scope.departments
                menu_history_rows = [
                    row for row in menu_history_rows
                    if department_scope.allows(row.get("values"), row.get("created_by_user_id"))
                ]
            # Registos inativos ou de uma aba oculta nao vao para o browser.
            _hidden_tabs = hidden_tab_keys_v1(
                session, entity_id=selected_entity_id, user_id=actor_user_id, menu_key=menu_key
            )
            if _hidden_tabs:
                menu_history_rows = [
                    row for row in menu_history_rows
                    if str(row.get("section_key") or "").strip().lower() not in _hidden_tabs
                    and not (
                        HIDDEN_INACTIVE_RECORDS_KEY_V1 in _hidden_tabs
                        and str(row.get("state") or "").strip().lower() == "inativo"
                    )
                ]
            sort_field = str(
                (sidebar_item.get("process_list_config") or {}).get("sort_field") or ""
            ).strip().lower()
            if sort_field and menu_history_rows:
                menu_history_rows.sort(
                    key=lambda row: str((row.get("values") or {}).get(sort_field) or "").casefold()
                )
            if menu_history_rows:
                menu_process_history_map[menu_key] = menu_history_rows
            continue
        history_storage_key = build_menu_process_records_storage_key(menu_key)
        if history_storage_key:
            menu_history_rows = parse_menu_process_records(actor_profile_fields.get(history_storage_key))
            if menu_history_rows:
                menu_process_history_map[menu_key] = menu_history_rows
    mark_absences(
        session, entity_id=selected_entity_id, history_map=menu_process_history_map, menu_settings=sidebar_menu_settings
    )
    mark_refused_simulate(
        session, entity_id=selected_entity_id, user_id=actor_user_id, history_map=menu_process_history_map,
        menu_settings=sidebar_menu_settings,
    )
    department_options = _active_department_options_v1(session, selected_entity_id)
    _decorate_sidebar_list_field_options_v1(
        sidebar_menu_settings=sidebar_menu_settings,
        visible_sidebar_menu_keys=set(visible_sidebar_menu_keys),
        menu_process_history_map=menu_process_history_map,
        selected_entity_id=selected_entity_id,
        department_options=department_options,
        departments_by_menu=departments_by_menu,
        user_department_options=_user_department_options_v1(
            department_options,
            actor_profile_fields,
            sees_all=sees_all_menus_v1(session, entity_id=selected_entity_id, user_id=actor_user_id),
            member_department_names=(
                [
                    str(row["department_name"])
                    for row in list_member_department_rows(
                        session,
                        entity_id=int(actor_entity_id),
                        entity_member_id=int(actor_entity_member.id),
                    )
                ]
                if actor_entity_id is not None and actor_entity_member is not None
                else []
            ),
        ),
        session=session,
        own_record_values=actor_profile_fields,
        department_member_options=(
            list_department_member_options(
                session,
                entity_id=int(actor_entity_id),
                exclude_member_id=int(actor_entity_member.id) if actor_entity_member is not None else None,
            )
            if actor_entity_id is not None
            else []
        ),
    )
    return {
        "actor_profile_fields": actor_profile_fields,
        "menu_process_values_map": menu_process_values_map,
        "menu_process_history_map": menu_process_history_map,
        "menu_process_quantity_values_map": menu_process_quantity_values_map,
    }


def _serialize_entity_row_v1(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "entity_number": row.entity_number if row.entity_number is not None else "-",
        "entity_number_sort_value": row.entity_number if row.entity_number is not None else "",
        "name": row.name,
        "acronym": row.acronym or "",
        "tax_id": row.tax_id or "",
        "email": row.email or "",
        "responsible_name": row.responsible_name or "",
        "door_number": row.door_number or "",
        "phone": row.phone or "",
        "address": row.address or "",
        "city": row.city or "",
        "freguesia": row.freguesia or "",
        "postal_code": row.postal_code or "",
        "country": row.country or "",
        "description": row.description or "",
        "profile_scope": (row.profile_scope or settings.ENTITY_PROFILE_SCOPE_LEGADO),
        "profile_scope_label": (
            "Gestora do tenant"
            if (row.profile_scope or settings.ENTITY_PROFILE_SCOPE_LEGADO) == settings.ENTITY_PROFILE_SCOPE_OWNER
            else "Entidade operacional"
        ),
        "logo_url": row.logo_url or "",
        "is_active": bool(row.is_active),
        "status_label": "Ativa" if row.is_active else "Inativa",
        "created_at": row.created_at.strftime("%Y-%m-%d %H:%M") if row.created_at else "-",
    }


def _resolve_scoped_entities(
    session: Session,
    allowed_entity_ids: set[int] | None,
) -> dict[str, Any]:
    scoped_entity_ids = sorted(allowed_entity_ids) if allowed_entity_ids is not None else []
    apply_scope_filter = allowed_entity_ids is not None

    entities_stmt = (
        select(Entity.id, Entity.name, Entity.entity_number)
       .where(Entity.is_active.is_(True))
       .order_by(Entity.name)
    )
    if apply_scope_filter:
        if scoped_entity_ids:
            entities_stmt = entities_stmt.where(Entity.id.in_(scoped_entity_ids))
        else:
            entities_stmt = entities_stmt.where(Entity.id == -1)
    entities = session.execute(entities_stmt).all()

    entity_rows_stmt = (
        select(
            Entity.id,
            Entity.entity_number,
            Entity.name,
            Entity.acronym,
            Entity.tax_id,
            Entity.email,
            Entity.responsible_name,
            Entity.door_number,
            Entity.phone,
            Entity.address,
            Entity.city,
            Entity.freguesia,
            Entity.postal_code,
            Entity.country,
            Entity.description,
            Entity.profile_scope,
            Entity.logo_url,
            Entity.is_active,
            Entity.created_at,
        )
       .order_by(
            Entity.entity_number.is_(None),
            Entity.entity_number.asc(),
            Entity.id.asc(),
        )
    )
    if apply_scope_filter:
        if scoped_entity_ids:
            entity_rows_stmt = entity_rows_stmt.where(Entity.id.in_(scoped_entity_ids))
        else:
            entity_rows_stmt = entity_rows_stmt.where(Entity.id == -1)

    recent_entities = session.execute(
        entity_rows_stmt.where(Entity.is_active.is_(True)).limit(10)
    ).all()
    inactive_entities_rows = session.execute(
        entity_rows_stmt.where(Entity.is_active.is_not(True))
    ).all()

    return {
        "scoped_entity_ids": scoped_entity_ids,
        "apply_scope_filter": apply_scope_filter,
        "entities": entities,
        "recent_entities": recent_entities,
        "inactive_entities_rows": inactive_entities_rows,
    }


def _resolve_scoped_users(
    session: Session,
    permissions: dict[str, Any],
    apply_scope_filter: bool,
    scoped_entity_ids: list[int],
    system_types: set[str] | None = None,
) -> dict[str, Any]:
    system_labels = system_profile_labels_v1(load_system_profile_options_v1(session))
    users_stmt = (
        select(
            User.id,
            User.member_id,
            Member.full_name,
            Member.primary_phone,
            User.login_email,
            User.account_status,
            User.system_type,
            User.created_at,
        )
       .join(Member, Member.id == User.member_id)
       .order_by(User.id.asc())
    )
    if system_types is not None:
        users_stmt = users_stmt.where(User.system_type.in_(sorted(system_types)))

    # Isolamento por entidade: so utilizadores com vinculo ativo na entidade da sessao,
    # e so se o ator tiver acesso de dados a ela. Filtro no SQL (nao carregar outros tenants).
    # A gestora do tenant NÃO vê dados operacionais de entidades Legado através deste filtro.
    _data_entity_ids: list[int] = []
    if apply_scope_filter:
        _allowed_data_ids = set(permissions.get("allowed_data_entity_ids") or set())
        _selected_id = permissions.get("selected_entity_id")
        if _selected_id is not None and int(_selected_id) in _allowed_data_ids:
            _data_entity_ids = [int(_selected_id)]
        users_stmt = users_stmt.where(
            User.member_id.in_(
                select(MemberEntity.member_id).where(
                    MemberEntity.status == MemberEntityStatus.ACTIVE.value,
                    MemberEntity.entity_id.in_(_data_entity_ids or [-1]),
                )
            )
        )
    user_rows = session.execute(users_stmt).all()

    member_ids = [int(row.member_id) for row in user_rows]

    entity_name_by_member_id: dict[int, str] = {}
    entity_id_by_member_id: dict[int, int] = {}
    entity_number_by_member_id: dict[int, int | None] = {}
    if member_ids:
        entity_name_stmt = (
            select(MemberEntity.member_id, MemberEntity.entity_id, Entity.name, Entity.entity_number)
           .join(Entity, Entity.id == MemberEntity.entity_id)
           .where(MemberEntity.member_id.in_(member_ids))
           .order_by(MemberEntity.member_id.asc(), MemberEntity.id.asc())
        )
        if apply_scope_filter:
            entity_name_stmt = entity_name_stmt.where(
                MemberEntity.entity_id.in_(_data_entity_ids or [-1])
            )

        for row in session.execute(entity_name_stmt).all():
            member_id_value = int(row.member_id)
            if member_id_value not in entity_name_by_member_id:
                entity_id_by_member_id[member_id_value] = int(row.entity_id)
                entity_name_by_member_id[member_id_value] = row.name
                entity_number_by_member_id[member_id_value] = row.entity_number

    # ID que se mostra: o do utilizador na entidade (entity_users.id). docs/specs/id-utilizador-por-entidade-v1.md
    entity_user_id_by_key: dict[tuple[int, str], int] = {}
    shown_entity_ids = sorted(set(entity_id_by_member_id.values()))
    if shown_entity_ids:
        for entity_user_row in session.execute(
            select(EntityUser.entity_id, EntityUser.login_email, EntityUser.id).where(
                EntityUser.entity_id.in_(shown_entity_ids)
            )
        ).all():
            entity_user_id_by_key[
                (int(entity_user_row.entity_id), str(entity_user_row.login_email or "").strip().lower())
            ] = int(entity_user_row.id)

    all_users = [
        {
            "id": row.id,
            "entity_user_id": entity_user_id_by_key.get(
                (
                    entity_id_by_member_id.get(int(row.member_id), -1),
                    str(row.login_email or "").strip().lower(),
                )
            ),
            "member_id": row.member_id,
            "full_name": row.full_name,
            "primary_phone": row.primary_phone or "-",
            "login_email": row.login_email,
            "account_status": normalize_user_account_status_v1(row.account_status),
            "account_status_label": user_account_status_label_pt_v1(row.account_status),
            "account_status_is_active": is_user_account_status_active_v1(row.account_status),
            "account_status_is_inactive": is_user_account_status_inactive_v1(row.account_status),
            "entity_id": entity_id_by_member_id.get(int(row.member_id)),
            "entity_name": entity_name_by_member_id.get(int(row.member_id), "-"),
            "entity_number": entity_number_by_member_id.get(int(row.member_id)),
            "system_type": normalize_user_system_type_v1(row.system_type),
            "system_type_label": get_user_system_type_label_v1(row.system_type, system_labels),
            "created_at": row.created_at.strftime("%Y-%m-%d %H:%M") if row.created_at else "-",
        }
        for row in user_rows
    ]
    pending_users = [
        row for row in all_users if row["account_status"] == UserAccountStatus.PENDING.value
    ]
    created_users = [
        row for row in all_users if row["account_status"] != UserAccountStatus.PENDING.value
    ]
    active_created_users = [
        row for row in created_users if is_user_account_status_active_v1(row["account_status"])
    ]
    # APPGENESIS_NON_ACTIVE_USERS_LIST_V1_START
    # Mostra no bloco inferior todos os utilizadores cujo estado seja diferente de Ativo.
    # Assim entram Pendente, Inativo, Bloqueado e outros estados futuros n?o ativos.
    inactive_users = [
        row
        for row in all_users
        if row["account_status"] != UserAccountStatus.ACTIVE.value
    ]
    # APPGENESIS_NON_ACTIVE_USERS_LIST_V1_END
    recent_users = all_users[:10]

    account_status_map = {
        UserAccountStatus.ACTIVE.value: 0,
        UserAccountStatus.PENDING.value: 0,
        UserAccountStatus.INACTIVE.value: 0,
        UserAccountStatus.BLOCKED.value: 0,
    }
    for row in all_users:
        normalized_status = str(row.get("account_status") or "").strip().lower()
        if normalized_status not in account_status_map:
            account_status_map[normalized_status] = 0
        account_status_map[normalized_status] += 1
    account_status_summary = [
        {"status": UserAccountStatus.ACTIVE.value, "count": account_status_map.get(UserAccountStatus.ACTIVE.value, 0)},
        {"status": UserAccountStatus.PENDING.value, "count": account_status_map.get(UserAccountStatus.PENDING.value, 0)},
        {"status": UserAccountStatus.INACTIVE.value, "count": account_status_map.get(UserAccountStatus.INACTIVE.value, 0)},
        {"status": UserAccountStatus.BLOCKED.value, "count": account_status_map.get(UserAccountStatus.BLOCKED.value, 0)},
    ]

    return {
        "all_users": all_users,
        "pending_users": pending_users,
        "created_users": created_users,
        "active_created_users": active_created_users,
        "inactive_users": inactive_users,
        "recent_users": recent_users,
        "account_status_summary": account_status_summary,
    }


def _resolve_company_profile_data(
    session: Session,
    selected_entity_id: int | None,
    permissions: dict[str, Any],
) -> dict[str, Any] | None:
    if selected_entity_id is None:
        return None
    data_ids = permissions.get("allowed_data_entity_ids") or set()
    if selected_entity_id not in data_ids:
        return None
    company_entity = session.get(Entity, selected_entity_id)
    if company_entity is None:
        return None
    return _serialize_entity_row_v1(company_entity)


def _apply_actor_access_filter_v1(
    session: Session,
    sidebar_menu_settings: list[dict[str, Any]],
    visible_sidebar_menu_keys: set[str],
    *,
    actor_user_id: int | None,
    selected_entity_id: int | None,
    current_entity_scope: str,
) -> set[str]:
    """Filtro de acesso por funcao (sempre ligado, para todos)."""
    actor_user = session.get(User, actor_user_id) if actor_user_id else None
    allowed_menu_keys = resolve_allowed_menu_keys_v1(
        session,
        entity_id=selected_entity_id,
        user_system_type=getattr(actor_user, "system_type", ""),
        user_id=actor_user_id,
    )
    # Objeto de autorizacao: campos fora do objeto dos perfis do ator deixam de aparecer (formulario e lista).
    for _row in sidebar_menu_settings:
        if not isinstance(_row, dict):
            continue
        # tab="*": o menu guarda todos os campos de todas as abas; a aba ativa e filtrada no browser.
        _field_levels = object_field_levels_v1(
            session,
            entity_id=selected_entity_id,
            user_id=actor_user_id,
            menu_key=str(_row.get("key") or ""),
            tab="*",
        )
        if _field_levels is None:
            continue
        _row["process_object_scopes"] = {
            _field: sorted(_scopes)
            for _field, _scopes in (object_field_scopes_v1(
                session,
                entity_id=selected_entity_id,
                user_id=actor_user_id,
                menu_key=str(_row.get("key") or ""),
            ) or {}).items()
        }
        for _list_key in ("process_visible_field_rows", "process_field_options", "process_additional_fields"):
            _items = _row.get(_list_key)
            if not isinstance(_items, list):
                continue
            # Lista completa guardada: as telas administrativas (Perfil, Sessoes) continuam a ve-la toda.
            _row.setdefault("_objeto_full", {}).setdefault(_list_key, list(_items))
            _kept_items = []
            for _item in _items:
                # Cabecalho e Grupo (dentro da aba) nao sao campos de dados: ficam sempre (titulos).
                if not isinstance(_item, dict) or str(_item.get("field_type") or "").lower() in {"header", "group"}:
                    _kept_items.append(_item)
                    continue
                _item_key = str(_item.get("field_key") or _item.get("key") or "").strip().lower()
                if _item_key not in _field_levels:
                    continue
                # Alterar desligado: campo so para visualizar (formulario bloqueia a edicao).
                _kept_items.append(_item if _field_levels[_item_key] else {**_item, "object_readonly": True})
            _row[_list_key] = _kept_items
        # Estado do registo: so aparece no formulario se o objeto dos perfis incluir o campo de estado.
        _status_key = str(_row.get("process_record_status_field_key") or "").strip().lower()
        if _status_key and _status_key not in _field_levels:
            _row["process_record_state_field_hidden"] = True
        elif _status_key and not _field_levels[_status_key]:
            _row["process_record_state_field_readonly"] = True
    # Abas ocultas pelos perfis ("Ocultar abas").
    for _row in sidebar_menu_settings:
        if isinstance(_row, dict):
            hide_process_tabs_v1(_row, hidden_tab_keys_v1(
                session,
                entity_id=selected_entity_id,
                user_id=actor_user_id,
                menu_key=str(_row.get("key") or ""),
            ))
    # Campos ocultos por funcao: as regras "ocultar" do utilizador entram na configuracao do processo.
    _fn_hide_rules = function_hide_rules_by_menu_v1(
        session, entity_id=selected_entity_id, user_id=actor_user_id
    )
    for _row in sidebar_menu_settings:
        _menu_rules = _fn_hide_rules.get(str(_row.get("key") or "").strip().lower()) if isinstance(_row, dict) else None
        if _menu_rules:
            # So em execucao: o editor de Campos subsequentes recebe a lista gravada (senao grava estas como "show").
            _row.setdefault("_objeto_full", {})["process_subsequent_fields"] = list(_row.get("process_subsequent_fields") or [])
            _row["process_subsequent_fields"] = list(_row.get("process_subsequent_fields") or []) + _menu_rules
    # Contactos e view de Meus dados: so os campos que Meus dados nao tem (e o Estado) se alteram.
    _meu_perfil_fields = next(
        (
            _row.get("process_additional_fields")
            for _row in sidebar_menu_settings
            if isinstance(_row, dict) and str(_row.get("key") or "").strip().lower() == "meu_perfil"
        ),
        None,
    )
    _contactos_levels = object_field_levels_v1(
        session, entity_id=selected_entity_id, user_id=actor_user_id, menu_key=CONTACTOS_VIEW_MENU_KEY
    )
    _equipa_levels = object_field_levels_v1(
        session, entity_id=selected_entity_id, user_id=actor_user_id, menu_key=EQUIPA_MENU_KEY
    )
    for _row in sidebar_menu_settings:
        if isinstance(_row, dict):
            mark_contactos_readonly_fields(_row, _meu_perfil_fields, _contactos_levels)
            hide_department_block_without_edit_v1(_row, _contactos_levels)
            mark_equipa_readonly_fields(_row, _equipa_levels)
            mark_answer_fields(_row)
    if allowed_menu_keys is not None:
        # Com o filtro, a permissao vem da funcao (nao de requires_admin).
        visible_sidebar_menu_keys = apply_access_filter_to_menu_keys_v1(
            get_visible_sidebar_menu_keys(
                sidebar_menu_settings,
                current_user_is_admin=True,
                current_entity_scope=current_entity_scope,
            ),
            allowed_menu_keys,
        )
    return drop_unavailable_module_menus_v1(
        session,
        visible_sidebar_menu_keys,
        entity_id=selected_entity_id,
        user_id=actor_user_id,
        user_system_type=getattr(actor_user, "system_type", ""),
    )


def resolve_visible_menu_keys_v1(
    session: Session,
    actor_user_id: int,
    actor_login_email: str,
    selected_entity_id: int | None,
) -> set[str]:
    """Menus visiveis ao ator, iguais aos de get_page_data, sem montar a pagina inteira.

    Para guardas de permissao (ex.: funcoes, departamentos) que so precisam de saber o menu.
    """
    permissions = get_user_entity_permissions(session, actor_user_id, actor_login_email, selected_entity_id)
    resolved_entity_id = permissions["selected_entity_id"]
    current_entity_scope = ""
    if resolved_entity_id is not None:
        linked_scope = linked_entity_profile_scope_v1(session, actor_user_id, resolved_entity_id)
        if linked_scope is not None:
            current_entity_scope = linked_scope
        else:
            current_entity_scope = str(
                session.execute(
                    select(Entity.profile_scope).where(Entity.id == resolved_entity_id).limit(1)
                ).scalar_one_or_none()
                or ""
            ).strip().lower()
    sidebar_menu_settings = get_sidebar_menu_settings(session, active_entity_id=resolved_entity_id)
    visible = get_visible_sidebar_menu_keys(
        sidebar_menu_settings,
        current_user_is_admin=bool(permissions["is_admin"]),
        current_entity_scope=current_entity_scope,
    )
    return {
        str(key or "").strip().lower()
        for key in _apply_actor_access_filter_v1(
            session,
            sidebar_menu_settings,
            visible,
            actor_user_id=actor_user_id,
            selected_entity_id=resolved_entity_id,
            current_entity_scope=current_entity_scope,
        )
    }


def resolve_actor_processes_v1(
    session: Session,
    actor_user_id: int | None,
    actor_login_email: str,
    selected_entity_id: int | None,
    *,
    include_records: bool = True,
) -> dict[str, Any]:
    """Menus, campos e registos que o ator pode ver, ja filtrados. Fonte unica da pagina do site e do app.

    include_records=False: so menus e campos (process_maps fica vazio).
    """
    actor_context = _resolve_actor_page_context(
        session, actor_user_id, actor_login_email, selected_entity_id
    )
    entity_id = actor_context["selected_entity_id"]
    menu_context = _resolve_sidebar_menu_context(
        session, actor_context["current_user_is_admin"], actor_context["current_entity_scope"], entity_id
    )
    sidebar_menu_settings = menu_context["sidebar_menu_settings"]
    visible_sidebar_menu_keys = _apply_actor_access_filter_v1(
        session,
        sidebar_menu_settings,
        menu_context["visible_sidebar_menu_keys"],
        actor_user_id=actor_user_id,
        selected_entity_id=entity_id,
        current_entity_scope=actor_context["current_entity_scope"],
    )
    process_maps: dict[str, Any] = {}
    if include_records:
        process_maps = _resolve_actor_menu_process_maps(
            session,
            actor_user_id,
            sidebar_menu_settings,
            visible_sidebar_menu_keys,
            entity_id,
        )
        # Criado por / Criado em: calculados na hora, so para quem os tem no Objeto.
        apply_system_fields_v1(
            session, sidebar_menu_settings, process_maps["menu_process_history_map"],
            entity_id=entity_id, user_id=actor_user_id,
        )
    return {
        "actor_context": actor_context,
        "menu_context": menu_context,
        "visible_sidebar_menu_keys": visible_sidebar_menu_keys,
        "process_maps": process_maps,
    }


def get_page_data(
    session: Session,
    actor_user_id: int | None = None,
    actor_login_email: str = "",
    selected_entity_id: int | None = None,
) -> dict[str, Any]:
    actor_processes = resolve_actor_processes_v1(
        session, actor_user_id, actor_login_email, selected_entity_id
    )
    actor_context = actor_processes["actor_context"]
    menu_context = actor_processes["menu_context"]
    process_maps = actor_processes["process_maps"]
    permissions = actor_context["permissions"]
    allowed_entity_ids = actor_context["allowed_entity_ids"]
    selected_entity_id = actor_context["selected_entity_id"]
    current_entity_scope = actor_context["current_entity_scope"]
    sidebar_menu_settings = menu_context["sidebar_menu_settings"]
    visible_sidebar_menu_keys = actor_processes["visible_sidebar_menu_keys"]
    actor_profile_fields = process_maps["actor_profile_fields"]
    menu_process_values_map = process_maps["menu_process_values_map"]
    menu_process_history_map = process_maps["menu_process_history_map"]
    menu_process_quantity_values_map = process_maps["menu_process_quantity_values_map"]

    profile_personal_visible_fields = list(MENU_MEU_PERFIL_FIELDS_DEFAULT)
    profile_personal_field_labels = dict(MENU_MEU_PERFIL_FIELD_LABELS)
    profile_personal_field_types: dict[str, str] = {}
    profile_personal_field_header_map: dict[str, str] = {}
    profile_personal_custom_field_meta: dict[str, dict[str, Any]] = {}
    profile_personal_subsequent_rules: list[dict[str, Any]] = []
    profile_personal_group_labels: dict[str, str] = {}
    profile_personal_additional_order: dict[str, int] = {}
    profile_personal_duplicate_custom_keys: set[str] = set()
    profile_personal_effective_visible_rows: list[dict[str, str]] = []
    # Cabecalhos dos grupos Multiplicar: a aba existe mesmo quando todos os campos dela estao no grupo.
    profile_quantity_header_keys: list[str] = []
    meu_perfil_builtin_duplicate_labels = {
        **dict(MENU_MEU_PERFIL_FIELD_LABELS),
        "pais": "País",
    }
    for sidebar_item in sidebar_menu_settings:
        if resolve_menu_key_alias(sidebar_item.get("key")) != MENU_MEU_PERFIL_KEY:
            continue
        # Campos subsequentes de Meus dados (ex.: Ligacao de escala so com Relacionamento Casado).
        profile_personal_subsequent_rules = [
            dict(rule)
            for rule in (sidebar_item.get("process_subsequent_fields") or [])
            if isinstance(rule, dict) and rule.get("field_key") and rule.get("trigger_field")
        ]
        quantity_repeated_field_keys = get_menu_process_quantity_repeated_field_keys(
            sidebar_item.get("process_quantity_fields")
        )
        profile_quantity_header_keys = [
            str(rule.get("header_key") or "").strip().lower()
            for rule in (sidebar_item.get("process_quantity_fields") or [])
            if isinstance(rule, dict) and str(rule.get("header_key") or "").strip()
        ]
        process_lists_by_key = {
            str(item.get("key") or "").strip().lower(): list(item.get("items") or [])
            for item in (sidebar_item.get("process_lists") or [])
            if str(item.get("key") or "").strip()
        }
        options = sidebar_item.get("process_field_options") or []
        option_labels = {
            str(item.get("key") or "").strip().lower(): str(item.get("label") or "").strip()
            for item in options
            if str(item.get("key") or "").strip()
        }
        option_types = {
            str(item.get("key") or "").strip().lower(): str(item.get("field_type") or "").strip().lower()
            for item in options
            if str(item.get("key") or "").strip()
        }
        if option_labels:
            profile_personal_field_labels = option_labels
        if option_types:
            profile_personal_field_types = option_types
        raw_header_map = sidebar_item.get("process_visible_field_header_map")
        if isinstance(raw_header_map, dict):
            mapped_header_map: dict[str, str] = {}
            for raw_key, raw_value in raw_header_map.items():
                clean_field_key = str(raw_key or "").strip().lower()
                clean_header_key = str(raw_value or "").strip().lower()
                if not clean_field_key or not clean_header_key:
                    continue
                resolved_builtin_key = resolve_meu_perfil_builtin_duplicate_field_key(
                    clean_field_key,
                    option_labels.get(clean_field_key, ""),
                    meu_perfil_builtin_duplicate_labels,
                )
                mapped_header_map[resolved_builtin_key or clean_field_key] = clean_header_key
            profile_personal_field_header_map = mapped_header_map
        raw_visible_rows = (
            sidebar_item.get("process_visible_field_rows")
            if isinstance(sidebar_item.get("process_visible_field_rows"), list)
            else []
        )
        effective_visible_rows: list[dict[str, str]] = []
        seen_effective_field_keys: set[str] = set()
        for raw_row in raw_visible_rows:
            if not isinstance(raw_row, dict):
                continue
            clean_field_key = str(raw_row.get("field_key") or "").strip().lower()
            if not clean_field_key:
                continue
            resolved_builtin_key = resolve_meu_perfil_builtin_duplicate_field_key(
                clean_field_key,
                option_labels.get(clean_field_key, ""),
                meu_perfil_builtin_duplicate_labels,
            )
            effective_field_key = resolved_builtin_key or clean_field_key
            if effective_field_key in seen_effective_field_keys:
                continue
            if clean_field_key in quantity_repeated_field_keys:
                continue
            seen_effective_field_keys.add(effective_field_key)
            effective_visible_rows.append(
                {
                    "field_key": effective_field_key,
                    "header_key": str(raw_row.get("header_key") or "").strip().lower(),
                }
            )
        if effective_visible_rows:
            profile_personal_effective_visible_rows = effective_visible_rows
            profile_personal_field_header_map = {
                str(row.get("field_key") or "").strip().lower(): str(row.get("header_key") or "").strip().lower()
                for row in effective_visible_rows
                if str(row.get("field_key") or "").strip() and str(row.get("header_key") or "").strip()
            }
        for additional_index, custom_field in enumerate(sidebar_item.get("process_additional_fields") or []):
            clean_key = str(custom_field.get("key") or "").strip().lower()
            profile_personal_additional_order[clean_key] = additional_index
            if not clean_key.startswith("custom_"):
                continue
            if is_meu_perfil_builtin_duplicate_field(
                clean_key,
                custom_field.get("label"),
                meu_perfil_builtin_duplicate_labels,
            ):
                profile_personal_duplicate_custom_keys.add(clean_key)
                continue
            field_type = str(custom_field.get("field_type") or "text").strip().lower()
            if field_type == "group":
                # Grupo (dentro da aba): so titulo dos campos agrupados, nao e um campo de dados.
                profile_personal_group_labels[clean_key] = str(custom_field.get("label") or clean_key).strip() or clean_key
                continue
            if field_type not in {"text", "nome", "number", "email", "phone", "date", "time", "flag", "header", "list"}:
                field_type = "text"
            try:
                parsed_size = int(str(custom_field.get("size") or "").strip())
            except (TypeError, ValueError):
                parsed_size = 30
            if field_type in {"text", "nome", "number", "email", "phone"}:
                field_size: int | None = max(1, min(parsed_size, 255))
            else:
                field_size = None
            raw_required = custom_field.get("is_required", custom_field.get("required"))
            if isinstance(raw_required, bool):
                is_required = raw_required
            else:
                is_required = str(raw_required or "").strip().lower() in {"1", "true", "sim", "yes", "on"}
            if field_type == "header":
                is_required = False
            list_key = str(
                custom_field.get("manual_list_key")
                or custom_field.get("list_key")
                or ""
            ).strip().lower()
            resolved_list_options = custom_field.get("list_options")
            profile_personal_custom_field_meta[clean_key] = {
                "field_type": field_type,
                "size": field_size,
                "is_required": is_required,
                "list_key": list_key,
                "button_style": str(custom_field.get("button_style") or "").strip().lower(),
                # Campo do administrador (Contactos) mostrado em Meus dados: so leitura.
                "readonly": bool(custom_field.get("contactos_admin")),
                # Layout do campo (regra de linhas igual a todos os processos: docs/specs/ocupacao-da-linha-v1.md).
                "occupation": str(custom_field.get("occupation") or "normal").strip().lower(),
                "row_size": int(custom_field.get("row_size") or 0) if str(custom_field.get("row_size") or "0").strip().isdigit() else 0,
                "field_group": str(custom_field.get("field_group") or "").strip().lower(),
                "list_source_type": str(custom_field.get("list_source_type") or "manual").strip().lower() or "manual",
                "automatic_source_process_key": str(custom_field.get("automatic_source_process_key") or "").strip().lower(),
                "automatic_source_section_key": str(custom_field.get("automatic_source_section_key") or "").strip().lower(),
                "automatic_source_field_key": str(custom_field.get("automatic_source_field_key") or "").strip().lower(),
                "automatic_only_active": bool(custom_field.get("automatic_only_active")),
                "list_options": (
                    list(resolved_list_options)
                    if field_type == "list" and isinstance(resolved_list_options, list)
                    else list(process_lists_by_key.get(list_key, [])) if field_type == "list" else []
                ),
            }
        visible_raw = sidebar_item.get("process_visible_fields") or []
        visible_fields: list[str] = []
        if profile_personal_effective_visible_rows:
            visible_fields = [
                str(row.get("field_key") or "").strip().lower()
                for row in profile_personal_effective_visible_rows
                if str(row.get("field_key") or "").strip()
            ]
        else:
            seen_visible_fields: set[str] = set()
            for raw_key in visible_raw:
                clean_field_key = str(raw_key or "").strip().lower()
                if not clean_field_key:
                    continue
                resolved_builtin_key = resolve_meu_perfil_builtin_duplicate_field_key(
                    clean_field_key,
                    option_labels.get(clean_field_key, ""),
                    meu_perfil_builtin_duplicate_labels,
                )
                effective_field_key = resolved_builtin_key or clean_field_key
                if (
                    clean_field_key not in profile_personal_field_labels
                    and effective_field_key not in profile_personal_field_labels
                    and effective_field_key not in MENU_MEU_PERFIL_FIELD_LABELS
                    and effective_field_key != "pais"
                ):
                    continue
                if effective_field_key in seen_visible_fields:
                    continue
                if clean_field_key in quantity_repeated_field_keys:
                    continue
                seen_visible_fields.add(effective_field_key)
                visible_fields.append(effective_field_key)
        if visible_fields:
            visible_fields = apply_meu_perfil_subsequent_visibility_v2(
                session=session,
                actor_user_id=actor_user_id,
                sidebar_item=sidebar_item,
                actor_profile_fields=actor_profile_fields,
                visible_fields=visible_fields,
                field_header_map=profile_personal_field_header_map,
            )
            profile_personal_visible_fields = visible_fields
        elif profile_personal_field_labels:
            profile_personal_visible_fields = [
                field_key
                for field_key in MENU_MEU_PERFIL_FIELDS_DEFAULT
                if field_key in profile_personal_field_labels
            ]
            if not profile_personal_visible_fields:
                profile_personal_visible_fields = [next(iter(profile_personal_field_labels.keys()))]
        break

    profile_personal_visible_fields = sorted(
        profile_personal_visible_fields,
        key=lambda field_key: (
            (1, profile_personal_additional_order[field_key])
            if field_key in profile_personal_additional_order
            else (0, 0)
        ),
    )
    # APPGENESIS_MEU_PERFIL_HEADER_TABS_ONLY_V1_START
    profile_personal_sections: list[dict[str, str]] = []
    profile_personal_field_section_map: dict[str, str] = {}
    header_section_order: list[str] = []
    header_section_seen: set[str] = set()

    profile_header_field_keys = {
        clean_key
        for clean_key, meta in profile_personal_custom_field_meta.items()
        if clean_key.startswith("custom_")
        and str((meta or {}).get("field_type") or "").strip().lower() == "header"
    }

    def append_profile_header_section_v1(raw_header_key: Any) -> None:
        clean_header_key = str(raw_header_key or "").strip().lower()

        if not clean_header_key:
            return

        if clean_header_key in header_section_seen:
            return

        if clean_header_key not in profile_header_field_keys:
            return

        section_label = profile_personal_field_labels.get(clean_header_key, "Aba")

        profile_personal_sections.append(
            {
                "key": clean_header_key,
                "label": section_label,
            }
        )
        header_section_order.append(clean_header_key)
        header_section_seen.add(clean_header_key)

    for field_key in profile_personal_visible_fields:
        clean_field_key = str(field_key or "").strip().lower()
        append_profile_header_section_v1(clean_field_key)

    for header_key in profile_personal_field_header_map.values():
        append_profile_header_section_v1(header_key)

    for header_key in profile_quantity_header_keys:
        append_profile_header_section_v1(header_key)

    profile_personal_sections.sort(
        key=lambda section: profile_personal_additional_order.get(section["key"], len(profile_personal_additional_order))
    )
    first_profile_header_key = profile_personal_sections[0]["key"] if profile_personal_sections else ""

    for field_key in profile_personal_visible_fields:
        clean_field_key = str(field_key or "").strip().lower()

        if not clean_field_key:
            continue

        field_type = str(profile_personal_field_types.get(clean_field_key) or "").strip().lower()

        if field_type == "header":
            continue

        configured_header_key = str(
            profile_personal_field_header_map.get(clean_field_key) or ""
        ).strip().lower()

        if configured_header_key in header_section_seen:
            profile_personal_field_section_map[clean_field_key] = configured_header_key
            continue

        profile_personal_field_section_map[clean_field_key] = first_profile_header_key
    # APPGENESIS_MEU_PERFIL_HEADER_TABS_ONLY_V1_END


    required_profile_fields = ["nome", "telefone", "email", "pais"]

    for required_field in required_profile_fields:
        if required_field not in profile_personal_field_labels:
            profile_personal_field_labels[required_field] = {
                "nome": "Nome",
                "telefone": "Telefone",
                "email": "Email",
                "pais": "País",
            }[required_field]

        if required_field not in profile_personal_visible_fields:
            if required_field == "pais" and "telefone" in profile_personal_visible_fields:
                profile_personal_visible_fields.insert(
                    profile_personal_visible_fields.index("telefone") + 1,
                    required_field,
                )
            elif required_field == "email" and "telefone" in profile_personal_visible_fields:
                profile_personal_visible_fields.insert(
                    profile_personal_visible_fields.index("telefone") + 1,
                    required_field,
                )
            elif required_field == "telefone" and "nome" in profile_personal_visible_fields:
                profile_personal_visible_fields.insert(
                    profile_personal_visible_fields.index("nome") + 1,
                    required_field,
                )
            else:
                profile_personal_visible_fields.append(required_field)

    # APPGENESIS_MEU_PERFIL_REQUIRED_SECTION_MAP_V1_START
    default_profile_header_section_v1 = header_section_order[0] if header_section_order else ""

    if "pais" not in profile_personal_field_section_map:
        profile_personal_field_section_map["pais"] = profile_personal_field_section_map.get(
            "telefone",
            default_profile_header_section_v1,
        )

    if "nome" not in profile_personal_field_section_map:
        profile_personal_field_section_map["nome"] = default_profile_header_section_v1

    if "telefone" not in profile_personal_field_section_map:
        profile_personal_field_section_map["telefone"] = profile_personal_field_section_map.get(
            "nome",
            default_profile_header_section_v1,
        )

    if "email" not in profile_personal_field_section_map:
        profile_personal_field_section_map["email"] = profile_personal_field_section_map.get(
            "telefone",
            default_profile_header_section_v1,
        )
    # APPGENESIS_MEU_PERFIL_REQUIRED_SECTION_MAP_V1_END


    scoped_entities = _resolve_scoped_entities(session, allowed_entity_ids)
    scoped_entity_ids = scoped_entities["scoped_entity_ids"]
    apply_scope_filter = scoped_entities["apply_scope_filter"]
    entities = scoped_entities["entities"]
    recent_entities = scoped_entities["recent_entities"]
    inactive_entities_rows = scoped_entities["inactive_entities_rows"]

    scoped_users = _resolve_scoped_users(
        session, permissions, apply_scope_filter, scoped_entity_ids
    )
    all_users = scoped_users["all_users"]
    pending_users = scoped_users["pending_users"]
    created_users = scoped_users["created_users"]
    active_created_users = scoped_users["active_created_users"]
    inactive_users = scoped_users["inactive_users"]
    recent_users = scoped_users["recent_users"]
    account_status_summary = scoped_users["account_status_summary"]
    # Administradores do sistema (gestao do owner): perfis Legado e Admin de TODAS as entidades,
    # sem o escopo da entidade da sessao. So o owner recebe esta lista (isolamento entre tenants).
    system_admin_active_users: list[dict[str, Any]] = []
    system_admin_inactive_users: list[dict[str, Any]] = []
    if permissions.get("can_manage_tenant_structure"):
        _system_admin_users = _resolve_scoped_users(
            session, permissions, False, [], system_types={"legado", "owner"}
        )
        system_admin_active_users = _system_admin_users["active_created_users"]
        system_admin_inactive_users = _system_admin_users["inactive_users"]

    company_profile_data = _resolve_company_profile_data(
        session, selected_entity_id, permissions
    )
    dados_empresa_config = load_dados_empresa_config_v1(session, selected_entity_id)
    # Rotulos da propria entidade (o menu "Default" do owner nao os substitui).
    rotulos_subprocessos = load_rotulos_v1(session, selected_entity_id)
    company_organizational_data = (
        get_dados_organizativos_v1(session, selected_entity_id)
        if company_profile_data is not None
        else {"calendario_ativo": False, "dias_de_culto": []}
    )

    return {
        "entities": [
            {
                "id": row.id,
                "name": row.name,
                "entity_number": row.entity_number,
            }
            for row in entities
        ],
        "account_status_summary": account_status_summary,
        "recent_entities": [_serialize_entity_row_v1(row) for row in recent_entities],
        "inactive_entities": [_serialize_entity_row_v1(row) for row in inactive_entities_rows],
        "recent_users": [
            {
                "id": row["id"],
                "entity_user_id": row.get("entity_user_id"),
                "full_name": row["full_name"],
                "login_email": row["login_email"],
                "account_status": row["account_status"],
                "account_status_label": row.get("account_status_label", user_account_status_label_pt_v1(row["account_status"])),
                "created_at": row["created_at"],
            }
            for row in recent_users
        ],
        "all_users": all_users,
        "created_users": created_users,
        "system_admin_active_users": system_admin_active_users,
        "system_admin_inactive_users": system_admin_inactive_users,
        "active_created_users": active_created_users,
        "inactive_users": inactive_users,
        "pending_users": pending_users,
        "entity_permissions": permissions,
        "company_profile_data": company_profile_data,
        "company_organizational_data": company_organizational_data,
        "entity_work_days": entity_work_days_v1(session, selected_entity_id),
        "dados_empresa_config": dados_empresa_config,
        "dados_empresa_grupos_visiveis": grupos_visiveis_ordenados_v1(dados_empresa_config),
        "dados_empresa_grupos_todos": grupos_ordenados_v1(dados_empresa_config),
        "rotulos_subprocessos": rotulos_subprocessos,
        "rotulos_subprocessos_editor": rotulos_editor_v1(list_admin_subprocess_configs(), rotulos_subprocessos),
        "current_user_can_manage_tenant_structure": bool(permissions.get("can_manage_tenant_structure", permissions.get("can_manage_all_entities", False))),
        "current_user_can_manage_all_entities": bool(permissions.get("can_manage_all_entities", False)),
        "current_entity_scope": current_entity_scope,
        "current_user_entity_id": actor_context["actor_entity_id"],
        "current_user_entity_name": actor_context["actor_entity_name"],
        "current_user_entity_number": actor_context["actor_entity_number"],
        "can_select_user_entity": actor_context["can_select_user_entity"],
        "entities_for_user_form": actor_context["entities_for_user_form"],
        "legacy_entities_for_admin_form": actor_context["legacy_entities_for_admin_form"],
        "entities_for_user_edit_form": actor_context["entities_for_user_edit_form"],
        "sidebar_menu_settings": sidebar_menu_settings,
        "active_menu_rows": menu_context["active_menu_rows"],
        "inactive_menu_rows": menu_context["inactive_menu_rows"],
        "sidebar_section_options": menu_context["sidebar_section_options"],
        "visible_sidebar_menu_keys": sorted(visible_sidebar_menu_keys),
        "menu_process_values_map": menu_process_values_map,
        "menu_process_history_map": menu_process_history_map,
        "menu_process_quantity_values_map": menu_process_quantity_values_map,
        "profile_personal_visible_fields": profile_personal_visible_fields,
        "phone_country_options": list_phone_country_options(),
        "personal_gender_options": PERSONAL_GENDER_OPTIONS,
        "profile_personal_field_labels": profile_personal_field_labels,
        "profile_personal_field_section_map": profile_personal_field_section_map,
        "profile_personal_sections": profile_personal_sections,
        "profile_personal_custom_field_meta": profile_personal_custom_field_meta,
        "profile_personal_subsequent_rules": profile_personal_subsequent_rules,
        "profile_personal_group_labels": profile_personal_group_labels,
        "menu_meu_perfil_field_options": [dict(item) for item in MENU_MEU_PERFIL_FIELD_OPTIONS],
        "menu_meu_perfil_field_labels": dict(MENU_MEU_PERFIL_FIELD_LABELS),
        "dashboard_data": get_home_dashboard_data(
            session,
            allowed_entity_ids=allowed_entity_ids,
        ),
    }

def get_home_dashboard_data(
    session: Session,
    allowed_entity_ids: set[int] | None = None,
) -> dict[str, Any]:
    apply_scope_filter = allowed_entity_ids is not None
    scoped_entity_ids = sorted(allowed_entity_ids) if allowed_entity_ids is not None else []

    entity_counts_stmt = select(Entity.is_active, func.count(Entity.id)).group_by(Entity.is_active)
    if apply_scope_filter:
        if scoped_entity_ids:
            entity_counts_stmt = entity_counts_stmt.where(Entity.id.in_(scoped_entity_ids))
        else:
            entity_counts_stmt = entity_counts_stmt.where(Entity.id == -1)

    entity_counts = session.execute(entity_counts_stmt).all()
    active_entities = 0
    inactive_entities = 0
    for row in entity_counts:
        if bool(row.is_active):
            active_entities = int(row[1])
        else:
            inactive_entities = int(row[1])

    if apply_scope_filter:
        if scoped_entity_ids:
            scoped_user_ids = [
                int(raw_id)
                for raw_id in session.execute(
                    select(User.id)
                   .join(MemberEntity, MemberEntity.member_id == User.member_id)
                   .where(
                        MemberEntity.status == MemberEntityStatus.ACTIVE.value,
                        MemberEntity.entity_id.in_(scoped_entity_ids),
                    )
                   .distinct()
                ).scalars().all()
            ]
        else:
            scoped_user_ids = []
    else:
        scoped_user_ids = []

    system_count_map: dict[str, int] = {"default": 0, "owner": 0, "legado": 0}
    if not apply_scope_filter or scoped_user_ids:
        system_stmt = select(User.system_type, func.count(User.id)).group_by(User.system_type)
        if apply_scope_filter:
            system_stmt = system_stmt.where(User.id.in_(scoped_user_ids))
        for row in session.execute(system_stmt).all():
            key = str(row[0] or "default").strip().lower()
            if key in system_count_map:
                system_count_map[key] = int(row[1])

    profile_labels = ["Default", "Owner", "Legado"]
    profile_values = [
        system_count_map.get("default", 0),
        system_count_map.get("owner", 0),
        system_count_map.get("legado", 0),
    ]

    total_entities = active_entities + inactive_entities
    if apply_scope_filter:
        total_users = len(scoped_user_ids)
    else:
        total_users = session.scalar(select(func.count(User.id))) or 0

    return {
        "entity_status": {
            "labels": ["Ativas", "Inativas"],
            "values": [active_entities, inactive_entities],
        },
        "users_by_profile": {
            "labels": profile_labels,
            "values": profile_values,
        },
        "totals": {
            "entities": int(total_entities),
            "users": int(total_users),
            "active_entities": int(active_entities),
            "inactive_entities": int(inactive_entities),
        },
    }

def get_form_defaults() -> dict[str, str]:
    return {
        "full_name": "",
        "primary_phone": "",
        "email": "",
        "entity_id": "",
        "entity_name": "",
        "entity_number": "",
        "account_status": UserAccountStatus.ACTIVE.value,
    }

def get_entity_form_defaults() -> dict[str, str]:
    return {
        "name": "",
        "acronym": "",
        "tax_id": "",
        "email": "",
        "responsible_name": "",
        "door_number": "",
        "address": "",
        "city": "",
        "freguesia": "",
        "postal_code": "",
        "country": "",
        "phone": "",
        "description": "",
        "login_directory": "",
        "profile_scope": settings.ENTITY_PROFILE_SCOPE_LEGADO,
        "created_at": date.today().strftime("%d/%m/%Y"),
    }

def get_entity_edit_defaults() -> dict[str, str]:
    return {
        "id": "",
        "entity_number": "-",
        "name": "",
        "acronym": "",
        "tax_id": "",
        "email": "",
        "responsible_name": "",
        "door_number": "",
        "address": "",
        "city": "",
        "freguesia": "",
        "postal_code": "",
        "country": "",
        "phone": "",
        "description": "",
        "login_directory": "",
        "profile_scope": settings.ENTITY_PROFILE_SCOPE_LEGADO,
        "created_at": "",
        "logo_url": "",
        "status": "active",
    }

def get_entity_edit_data(
    session: Session,
    entity_id: int | None,
    allowed_entity_ids: set[int] | None = None,
) -> dict[str, str]:
    defaults = get_entity_edit_defaults()
    if entity_id is None:
        return defaults

    if allowed_entity_ids is not None and int(entity_id) not in allowed_entity_ids:
        return defaults

    entity = session.get(Entity, entity_id)
    if entity is None:
        return defaults

    return {
        "id": str(entity.id),
        "entity_number": str(entity.entity_number) if entity.entity_number is not None else "-",
        "name": entity.name or "",
        "acronym": entity.acronym or "",
        "tax_id": entity.tax_id or "",
        "email": entity.email or "",
        "responsible_name": entity.responsible_name or "",
        "door_number": entity.door_number or "",
        "address": entity.address or "",
        "city": entity.city or "",
        "freguesia": entity.freguesia or "",
        "postal_code": entity.postal_code or "",
        "country": entity.country or "",
        "phone": entity.phone or "",
        "description": entity.description or "",
        "login_directory": entity.login_directory or "",
        "profile_scope": entity.profile_scope or settings.ENTITY_PROFILE_SCOPE_LEGADO,
        "created_at": entity.created_at.strftime("%d/%m/%Y") if entity.created_at else "",
        "logo_url": entity.logo_url or "",
        "status": "active" if entity.is_active else "inactive",
    }

def get_user_edit_defaults() -> dict[str, str]:
    return {
        "id": "",
        "full_name": "",
        "primary_phone": "",
        "email": "",
        "entity_id": "",
        "entity_name": "",
        "entity_number": "",
        "account_status": UserAccountStatus.ACTIVE.value,
        "system_type": "default",
    }

def get_user_edit_data(
    session: Session,
    user_id: int | None,
    allowed_entity_ids: set[int] | None = None,
) -> dict[str, str]:
    defaults = get_user_edit_defaults()
    if user_id is None:
        return defaults

    row = session.execute(
        select(
            User.id,
            User.member_id,
            Member.full_name,
            Member.primary_phone,
            User.login_email,
            User.account_status,
            User.system_type,
        )
       .join(Member, Member.id == User.member_id)
       .where(User.id == user_id)
    ).one_or_none()
    if row is None:
        return defaults

    member_entity_stmt = (
        select(MemberEntity.entity_id)
       .where(MemberEntity.member_id == row.member_id)
       .order_by(MemberEntity.id.asc())
    )
    if allowed_entity_ids is not None:
        if allowed_entity_ids:
            member_entity_stmt = member_entity_stmt.where(
                MemberEntity.entity_id.in_(sorted(allowed_entity_ids))
            )
        else:
            return defaults

    member_entity_id = session.scalar(member_entity_stmt.limit(1))
    if allowed_entity_ids is not None and member_entity_id is None:
        return defaults

    entity_number_value: int | None = None
    entity_name_value = ""
    if member_entity_id is not None:
        entity_row = session.execute(
            select(Entity.name, Entity.entity_number)
           .where(Entity.id == member_entity_id)
           .limit(1)
        ).one_or_none()
        if entity_row is not None:
            entity_name_value = entity_row.name or ""
            entity_number_value = entity_row.entity_number

    return {
        "id": str(row.id),
        "full_name": row.full_name or "",
        "primary_phone": row.primary_phone or "",
        "email": row.login_email or "",
        "entity_id": str(member_entity_id) if member_entity_id is not None else "",
        "entity_name": entity_name_value,
        "entity_number": str(entity_number_value) if entity_number_value is not None else "",
        "account_status": row.account_status or UserAccountStatus.ACTIVE.value,
        "system_type": normalize_user_system_type_v1(row.system_type),
    }

def get_next_entity_number(session: Session) -> int:
    used_numbers = session.scalars(
        select(Entity.entity_number)
       .where(
            Entity.entity_number.is_not(None),
            Entity.entity_number >= settings.ENTITY_NUMBER_MIN,
            Entity.entity_number <= settings.ENTITY_NUMBER_MAX,
        )
       .order_by(Entity.entity_number.asc())
    ).all()
    used_set = {int(number) for number in used_numbers if isinstance(number, int)}
    for candidate in range(settings.ENTITY_NUMBER_MIN, settings.ENTITY_NUMBER_MAX + 1):
        if candidate not in used_set:
            return candidate
    return settings.ENTITY_NUMBER_MAX

def build_users_new_url(**query_params: str) -> str:
    clean_query_params = {
        key: value
        for key, value in query_params.items()
        if isinstance(value, str) and value.strip()
    }
    if not clean_query_params:
        return "/users/new"
    return f"/users/new?{urlencode(clean_query_params)}"

__all__ = [
    "get_page_data",
    "resolve_actor_processes_v1",
    "get_home_dashboard_data",
    "get_form_defaults",
    "get_entity_form_defaults",
    "get_entity_edit_defaults",
    "get_entity_edit_data",
    "get_user_edit_defaults",
    "get_user_edit_data",
    "get_next_entity_number",
    "build_users_new_url",
]
