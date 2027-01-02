from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import (
    Request,
    status,
)
from fastapi.responses import (
    HTMLResponse,
    RedirectResponse,
)
from sqlalchemy import select

# APPGENESIS_ADMIN_SUBPROCESS_PAGE_IMPORTS_V2_START
from appgenesis.admin_subprocesses.rotulos import apply_rotulos_v1
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    actor_manages_only_member_functions_v1,
    get_user_function_keys_v1,
    list_assignable_functions_v1,
    list_unmanaged_user_functions_v1,
    user_functions_entity_id_v1,
)
from appgenesis.admin_subprocesses.registry import (
    ADMIN_SISTEMA_CONFIG,
    ENTIDADE_CONFIG,
    LEGACY_ADMIN_TAB_KEY,
    UTILIZADOR_CONFIG,
    get_admin_subprocess_config,
)
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import AuthorizationProfileAdminRepository
from dataclasses import replace as _dataclass_replace

from appgenesis.admin_subprocesses.service import build_admin_subprocess_state, find_admin_subprocess_row
from appgenesis.admin_subprocesses.models import AdminSubprocessState
from appgenesis.services.list_actions import LIST_ACTIONS, list_action_tabs_v1
from appgenesis.services.transport_imports import list_imports
from appgenesis.services.transport_requests import build_transport_state, can_use_transports_v1, transport_enabled
from appgenesis.services.access_actions import actions_label
from appgenesis.services.auth_profile_entity_scope import (
    build_auth_profile_config_for_context_v1,
    build_auth_profile_entity_context_v1,
    get_entity_profile_scope_v1,
    lock_visibility_scope_field_v1,
)
from appgenesis.services.process_tabs import (
    ADMINISTRATIVO_TAB_TARGETS_V1,
    administrativo_tab_target_v1,
    resolve_process_tabs_v1,
    restrict_admin_process_tabs_v1,
)
from appgenesis.services.process_settings.normalizers import (
    MENU_CONFIG_SIDEBAR_SECTION_KEY,
    _load_menu_config,
)
from appgenesis.services.process_settings.additional_field_service import resolve_multiply_group_rule_key_v1
from appgenesis.services.process_settings.list_service import (
    get_process_list_source_menus_v1,
    get_process_list_source_subprocess_map_v1,
)
# APPGENESIS_ADMIN_SUBPROCESS_PAGE_IMPORTS_V2_END
from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import (
    MENU_CONFIG_SIDEBAR_SECTIONS_KEY,
    MENU_MEU_PERFIL_KEY,
    can_configure_menu_fields_v1,
    normalize_sidebar_sections,
    delete_sidebar_menu_setting,
    get_sidebar_menu_settings,
    resolve_menu_key_alias,
)
from appgenesis.modules.menus import module_menu_route_v1
from appgenesis.services.auth import is_admin_user
from appgenesis.services.entity_module_toggles import (
    list_configurable_modules_v1,
    list_entity_module_toggles_v1,
    pode_gerir_modulos_v1,
)
from appgenesis.services.page import (
    _active_department_options_v1,
    get_entity_edit_data,
    get_entity_form_defaults,
    get_form_defaults,
    get_next_entity_number,
    get_page_data,
    get_user_edit_data,
)
from appgenesis.services.whatsapp_settings import public_whatsapp_settings
from appgenesis.services.access_filter import (
    MENU_SESSOES_KEY_V1,
    administrativo_allowed_tabs_v1,
    automatic_user_functions_v1,
    can_act_on_menu_v1,
)
from appgenesis.services.support_tickets import build_support_context
from appgenesis.services.home_cards import build_home_blocks_v1
from appgenesis.services.leader_home import normalize_leader_blocks_v1
from appgenesis.services.support_entity_links import build_entity_links_context
from appgenesis.services.permissions import get_user_entity_permissions, is_entity_admin_v1
from appgenesis.services.profile import get_user_personal_data
from appgenesis.services.system_profiles import load_system_profile_options_v1
from appgenesis.services.mobile_settings import mobile_settings_editor_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.sidebar_section_ownership import (
    can_manage_section,
    filter_sections_for_entity,
    is_section_visible_to_entity,
    load_section_creator_map_v1,
    is_section_listed_for_entity_v1,
    load_section_owner_map_v1,
    resolve_entity_number_v1,
    session_entity_display_v1,
    with_session_entity_number_v1,
)
from appgenesis.web.templates import templates
from appgenesis.models import (
    Entity,
    User,
)

from appgenesis.routes.profile.router import router


ESTRUTURAS_MENU_KEY_V1 = "sessoes"
ESTRUTURAS_MENU_TARGETS_V1 = {
    "#admin-account-create-card",
    "#admin-account-status-card",
    "#settings-card",
    "#settings-menu-edit-card",
    "#menu-subprocess-card",
    "#menu-subprocess-card-active",
    "#menu-subprocess-card-inactive",
}
ESTRUTURAS_SESSOES_TARGETS_V1 = {
    "#admin-sidebar-sections-card",
    "#admin-sidebar-sections-form-card",
    "#mensagens-settings-card",
}

def _normalize_card_target_v1(raw_target: str) -> str:
    clean_target = str(raw_target or "").strip()
    if not clean_target:
        return ""
    return clean_target if clean_target.startswith("#") else f"#{clean_target.lstrip('#')}"

def _normalize_authorization_profile_target_v1(raw_target: str) -> str:
    clean_target = _normalize_card_target_v1(raw_target).lower()
    if not clean_target:
        return ""

    target_alias_map = {
        "#auth-profile": "#auth-profile-card",
        "#auth-profile-card": "#auth-profile-card",
        "#auth-profile-active-card": "#auth-profile-card",
        "#auth-profile-inactive-card": "#auth-profile-card",
        "#auth-profile-form-card": "#auth-profile-card",
    }
    return target_alias_map.get(clean_target, "")

def _normalize_tab_target_for_match_v1(raw_target: str, *, menu_key: str = "") -> str:
    clean_target = _normalize_card_target_v1(raw_target).lower()
    if not clean_target:
        return ""

    clean_menu_key = resolve_menu_key_alias(menu_key)

    if resolve_menu_key_alias(menu_key) == "perfil_de_autorizacao":
        normalized_auth_target = _normalize_authorization_profile_target_v1(clean_target)
        if normalized_auth_target:
            return normalized_auth_target

    if clean_menu_key == ESTRUTURAS_MENU_KEY_V1 and clean_target == "#settings-menu-edit-card":
        return "#menu-subprocess-card"

    if clean_target.endswith("-active"):
        return clean_target[:-7]
    if clean_target.endswith("-inactive"):
        return clean_target[:-9]
    if clean_target.endswith("-form-card"):
        return f"{clean_target[:-10]}-card"
    return clean_target

def _targets_match_for_menu_v1(menu_key: str, left_target: str, right_target: str) -> bool:
    return _normalize_tab_target_for_match_v1(
        left_target,
        menu_key=menu_key,
    ) == _normalize_tab_target_for_match_v1(
        right_target,
        menu_key=menu_key,
    )

def _resolve_active_tab_index_v1(
    *,
    menu_key: str,
    initial_menu_tabs: list[dict[str, Any]],
    initial_menu_target: str,
    initial_dynamic_process_section: str = "",
    initial_admin_tab: str = "",
) -> int:
    if not initial_menu_tabs:
        return 0

    for idx, tab in enumerate(initial_menu_tabs):
        tab_section = str(tab.get("dynamic_process_section", "") or "")
        if _targets_match_for_menu_v1(menu_key, tab.get("target", ""), initial_menu_target):
            if not tab_section or tab_section == initial_dynamic_process_section:
                return idx

    # Aba pedida por admin_tab: o alvo da aba pode diferir do card inicial (ex.: Entidade abre a lista).
    clean_admin_tab = str(initial_admin_tab or "").strip().lower()
    if menu_key == "administrativo" and clean_admin_tab:
        for idx, tab in enumerate(initial_menu_tabs):
            if str(tab.get("key") or "").strip().lower() == clean_admin_tab:
                return idx

    if initial_dynamic_process_section:
        for idx, tab in enumerate(initial_menu_tabs):
            tab_section = str(tab.get("dynamic_process_section", "") or "")
            if tab_section == initial_dynamic_process_section:
                return idx

    return 0

def _resolve_settings_edit_origin_menu_v1(raw_resolved_menu: str) -> str:
    """Devolve o menu/contexto real com que o pedido chegou, para o editor de processo usar como
    redirect_menu. Deve ser chamado com o menu ANTES de _resolve_estruturas_navigation_context_v1
    o reescrever para ESTRUTURAS_MENU_KEY_V1 (que serve apenas para escolher o titulo/breadcrumb
    renderizado, nao para identificar o contexto onde o utilizador realmente estava). O card do
    editor (#settings-menu-edit-card) so aceita "administrativo" ou ESTRUTURAS_MENU_KEY_V1
    (data-menu-scope="administrativo,sessoes"); qualquer outro valor de origem cai no padrao
    historico ESTRUTURAS_MENU_KEY_V1.
    """
    if raw_resolved_menu in {"administrativo", ESTRUTURAS_MENU_KEY_V1}:
        return raw_resolved_menu
    return ESTRUTURAS_MENU_KEY_V1

def _resolve_estruturas_navigation_context_v1(
    *,
    resolved_menu: str,
    resolved_admin_tab: str,
    settings_edit_key: str,
    target: str,
    sidebar_section_edit_key: str,
) -> tuple[str, str]:
    clean_menu = resolve_menu_key_alias(resolved_menu)
    clean_admin_tab = str(resolved_admin_tab or "").strip().lower()
    if clean_admin_tab in {"menu", "definicoes"}:
        clean_admin_tab = "contas"

    clean_target = _normalize_card_target_v1(target)
    is_sessoes_context = (
        bool(str(sidebar_section_edit_key or "").strip())
        or clean_admin_tab == "sessoes"
        or clean_target in ESTRUTURAS_SESSOES_TARGETS_V1
    )
    is_menu_context = (
        bool(str(settings_edit_key or "").strip())
        or clean_admin_tab == "contas"
        or clean_target in ESTRUTURAS_MENU_TARGETS_V1
    )

    if clean_menu == ESTRUTURAS_MENU_KEY_V1:
        if clean_admin_tab == "departamentos" or clean_target.startswith("#departamentos-"):
            return clean_menu, "departamentos"
        if clean_admin_tab == "mensagens" or clean_target == "#mensagens-settings-card":
            return clean_menu, "mensagens"
        return clean_menu, "contas" if is_menu_context else "sessoes"

    if clean_menu == "administrativo" and (is_sessoes_context or is_menu_context):
        return ESTRUTURAS_MENU_KEY_V1, "sessoes" if is_sessoes_context else "contas"

    return clean_menu, clean_admin_tab

def _resolve_first_dynamic_section_key(menu_row: dict[str, Any] | None) -> str:
    if not isinstance(menu_row, dict):
        return "__empty__"
    raw_rows = menu_row.get("process_visible_field_rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        return "__empty__"

    section_order: list[str] = []
    seen_sections: set[str] = set()
    first_field_key = ""
    for raw_row in raw_rows:
        if not isinstance(raw_row, dict):
            continue
        field_key = str(raw_row.get("field_key") or "").strip().lower()
        if not field_key:
            continue
        if not first_field_key:
            first_field_key = field_key
        header_key = str(raw_row.get("header_key") or "").strip().lower()
        section_key = header_key or "__geral__"
        if section_key in seen_sections:
            continue
        seen_sections.add(section_key)
        section_order.append(section_key)

    if not section_order:
        return "__empty__"
    if len(section_order) == 1 and section_order[0] == "__geral__":
        return f"field:{first_field_key}" if first_field_key else "__empty__"
    return section_order[0]

def _resolve_initial_menu_target(
    resolved_menu: str,
    resolved_profile_tab: str,
    resolved_admin_tab: str,
    settings_edit_key: str,
    can_manage_tenant_structure: bool,
    sidebar_menu_settings: list[dict[str, Any]],
    query_edit_params: dict[str, str] | None = None,
) -> tuple[str, str]:
    clean_menu_key = resolve_menu_key_alias(resolved_menu)
    clean_query_edit_params = query_edit_params or {}
    settings_by_key = {
        str(raw_row.get("key") or "").strip().lower(): raw_row
        for raw_row in sidebar_menu_settings
        if isinstance(raw_row, dict) and str(raw_row.get("key") or "").strip()
    }

    if clean_menu_key == "home":
        return "#home-summary-card", ""
    if clean_menu_key == "perfil":
        return "#perfil-pessoal-card", ""
    if clean_menu_key == "servicos_e_suporte":
        return "#suporte-card", ""
    if clean_menu_key == "administrativo":
        if settings_edit_key:
            return "#settings-menu-edit-card", ""
        if resolved_admin_tab == "contas":
            return "#menu-subprocess-card-active", ""
        if resolved_admin_tab == "utilizador":
            return "#create-user-card", ""
        if resolved_admin_tab == LEGACY_ADMIN_TAB_KEY:
            return "#system-admins-card", ""
        if resolved_admin_tab == "perfil_de_autorizacao":
            return "#auth-profile-card", ""
        if resolved_admin_tab == "funcoes_administrativas":
            return "#funcoes-administrativas-card", ""
        if resolved_admin_tab == "dados_empresa":
            return "#empresa-card", ""
        # Entidade abre a lista de entidades recentes (comportamento atual), nao o formulario.
        configured_admin_target = "" if resolved_admin_tab == "entidade" else administrativo_tab_target_v1(resolved_admin_tab)
        if configured_admin_target:
            return configured_admin_target, ""
        return "#recent-entities-card", ""
    if clean_menu_key == ESTRUTURAS_MENU_KEY_V1:
        if settings_edit_key:
            return "#settings-menu-edit-card", ""
        if resolved_admin_tab == "contas":
            return "#menu-subprocess-card-active", ""
        if resolved_admin_tab == "mensagens":
            return "#mensagens-settings-card", ""
        return "#admin-sidebar-sections-card", ""
    if clean_menu_key == "configuracao":
        if settings_edit_key:
            return "#settings-menu-edit-card", ""
        return "#admin-account-status-card", ""
    if clean_menu_key == MENU_MEU_PERFIL_KEY:
        return "#perfil-pessoal-card", ""
    if clean_menu_key == "perfil_de_autorizacao":
        clean_auth_profile_edit_key = str(
            clean_query_edit_params.get("auth_profile_edit_key") or ""
        ).strip()
        if clean_auth_profile_edit_key:
            return "#auth-profile-form-card", ""

    matched_menu_row = settings_by_key.get(clean_menu_key)
    if matched_menu_row is not None:
        native_default_target = _normalize_card_target_v1(
            matched_menu_row.get("admin_subprocess_default_target")
        )
        native_edit_target = _normalize_card_target_v1(
            matched_menu_row.get("admin_subprocess_edit_target")
        )
        native_edit_param = str(
            matched_menu_row.get("admin_subprocess_edit_param") or ""
        ).strip()
        active_edit_value = str(clean_query_edit_params.get(native_edit_param) or "").strip()

        if native_default_target:
            if native_edit_target and active_edit_value:
                return native_edit_target, ""
            return native_default_target, ""
        return "#dynamic-process-card", _resolve_first_dynamic_section_key(matched_menu_row)
    return "", ""

def _find_sidebar_menu_setting_by_key_v1(
    sidebar_menu_settings: list[dict[str, Any]],
    menu_key: str,
) -> dict[str, Any] | None:
    clean_menu_key = resolve_menu_key_alias(menu_key)

    for raw_row in sidebar_menu_settings:
        if not isinstance(raw_row, dict):
            continue

        row_key = resolve_menu_key_alias(raw_row.get("key"))

        if row_key == clean_menu_key:
            return raw_row

    return None

def _resolve_dynamic_process_section_for_menu_v1(
    sidebar_menu_settings: list[dict[str, Any]],
    menu_key: str,
) -> str:
    menu_row = _find_sidebar_menu_setting_by_key_v1(sidebar_menu_settings, menu_key)

    if menu_row is None:
        return ""

    resolved_section = _resolve_first_dynamic_section_key(menu_row)

    if resolved_section == "__empty__":
        return ""

    return resolved_section

def _build_auth_profile_return_url_v1(
    *,
    sidebar_menu_settings: list[dict[str, Any]],
    dynamic_process_section: str = "",
    target: str = "",
    menu: str = "perfil_de_autorizacao",
) -> str:
    clean_target = _normalize_card_target_v1(target)
    if not clean_target or clean_target == "#auth-profile-active-card":
        clean_target = "#auth-profile-card"
    clean_dynamic_section = str(dynamic_process_section or "").strip()

    if not clean_dynamic_section:
        clean_dynamic_section = _resolve_dynamic_process_section_for_menu_v1(
            sidebar_menu_settings,
            "perfil_de_autorizacao",
        )

    query_params: dict[str, str] = {
        "menu": menu,
        "target": clean_target,
    }

    if clean_dynamic_section:
        query_params["dynamic_process_section"] = clean_dynamic_section

    return f"/users/new?{urlencode(query_params)}{clean_target}"

def _normalize_sidebar_section_status_for_page_v22(raw_status: object, raw_is_active: object = None) -> str:
    if raw_is_active is False:
        return "inativo"

    clean_status = str(raw_status or "").strip().lower()

    if clean_status in {"inativo", "inactive", "0", "false", "no", "nao", "não", "off"}:
        return "inativo"

    return "ativo"

def _sidebar_section_is_active_for_page_v22(section: dict[str, Any]) -> bool:
    if not isinstance(section, dict):
        return True

    return _normalize_sidebar_section_status_for_page_v22(
        section.get("status"),
        section.get("is_active"),
    ) == "ativo"

def _resolve_sidebar_sections_from_page_data_v22(page_data: dict[str, Any]) -> list[dict[str, Any]]:
    raw_sections = page_data.get("sidebar_section_options")

    if isinstance(raw_sections, list):
        return normalize_sidebar_sections(raw_sections)

    for menu_row in page_data.get("sidebar_menu_settings", []):
        if not isinstance(menu_row, dict):
            continue

        row_key = str(menu_row.get("key") or menu_row.get("menu_key") or "").strip().lower()

        if row_key != "administrativo":
            continue

        for possible_key in (
            MENU_CONFIG_SIDEBAR_SECTIONS_KEY,
            "sidebar_sections",
            "sections",
            "admin_sidebar_sections",
        ):
            possible_sections = menu_row.get(possible_key)

            if isinstance(possible_sections, list):
                return normalize_sidebar_sections(possible_sections)

        menu_config = menu_row.get("menu_config")

        if isinstance(menu_config, dict):
            possible_sections = menu_config.get(MENU_CONFIG_SIDEBAR_SECTIONS_KEY)

            if isinstance(possible_sections, list):
                return normalize_sidebar_sections(possible_sections)

    return []

def _auth_object_rows_v1(session: Any, page_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Linhas de menu para o Objeto de autorizacao: o nome do campo vem da entidade que tem o menu.

    Menus criados por outras entidades (ex.: Musicas da 1001) usam a configuracao dessa entidade.
    """
    from appgenesis.menu_settings import get_sidebar_menu_settings
    from appgenesis.services.owner_scope import OWNER_ENTITY_NUMBER_V1

    rows_by_key: dict[str, dict[str, Any]] = {
        str(row.get("key") or "").strip().lower(): row for row in page_rows if isinstance(row, dict)
    }
    entity_ids = session.execute(
        select(Entity.id).where(Entity.is_active.is_(True), Entity.entity_number != OWNER_ENTITY_NUMBER_V1)
    ).scalars().all()
    for entity_id in entity_ids:
        for row in get_sidebar_menu_settings(session, active_entity_id=int(entity_id)) or []:
            key = str(row.get("key") or "").strip().lower()
            if key:
                rows_by_key[key] = row
    return list(rows_by_key.values())


def _split_sidebar_sections_for_page_v22(
    page_data: dict[str, Any],
    sidebar_section_edit_key: str,
    list_owner_map: dict[str, int] | None = None,
    list_entity_number: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    all_sections = _resolve_sidebar_sections_from_page_data_v22(page_data)
    if list_owner_map is not None:
        all_sections = [
            section
            for section in all_sections
            if is_section_listed_for_entity_v1(list_owner_map, section.get("key"), list_entity_number)
        ]

    active_sections = [
        section
        for section in all_sections
        if _sidebar_section_is_active_for_page_v22(section)
    ]

    inactive_sections = [
        section
        for section in all_sections
        if not _sidebar_section_is_active_for_page_v22(section)
    ]

    clean_edit_key = str(sidebar_section_edit_key or "").strip().lower()
    edit_data = None

    if clean_edit_key:
        for section in all_sections:
            section_key = str(section.get("key") or "").strip().lower()

            if section_key == clean_edit_key:
                edit_data = dict(section)
                break

    return active_sections, inactive_sections, edit_data

# APPGENESIS_SESSOES_BACKEND_SPLIT_ENTIDADE_V22_END

def _menu_missing_actions_by_menu_v1(session: Any, request: Request, menu_keys: Any) -> dict[str, list[str]]:
    # Acoes que o utilizador NAO tem em cada menu (exibir/editar/criar/eliminar). Vazio = tudo permitido.
    # Vai para a pagina inteira: a navegacao entre menus e no browser (sem recarregar).
    from appgenesis.services.access_actions import ALL_ACTIONS
    from appgenesis.services.access_filter import resolve_menu_actions_map_v1

    current_user = get_current_user(request, session)
    if current_user is None:
        return {}
    user = session.get(User, current_user["id"])
    allowed_by_menu = resolve_menu_actions_map_v1(
        session,
        entity_id=get_session_entity_id(request),
        user_system_type=getattr(user, "system_type", ""),
        menu_keys=menu_keys,
        user_id=current_user["id"],
    )
    return {
        menu_key: [action for action in ALL_ACTIONS if action not in allowed]
        for menu_key, allowed in allowed_by_menu.items()
    }


@router.get("/users/new", response_class=HTMLResponse)
@cached_request
def new_user_page(
    request: Request,
    success: str | None = None,
    error: str | None = None,
    invite_link: str | None = None,
    entity_success: str | None = None,
    entity_error: str | None = None,
    profile_success: str | None = None,
    profile_error: str | None = None,
    settings_success: str | None = None,
    settings_error: str | None = None,
    profile_tab: str = "pessoal",
    menu: str = "home",
    admin_tab: str = "entidade",
    entity_edit_id: str = "",
    user_edit_id: str = "",
    entity_view: str = "",
    user_view: str = "",
    settings_edit_key: str = "",
    settings_action: str = "",
    settings_tab: str = "",
    target: str = "",
    profile_section: str = "",
    dynamic_process_section: str = "",
    section_key: str = "",
    sidebar_section_edit_key: str = "",
    auth_profile_edit_key: str = "",
    auth_profile_copy_key: str = "",
    functions_edit_key: str = "",
    functions_copy_key: str = "",
    departments_edit_key: str = "",
    appgenesis_after_save: str = "",
    support_ticket: str = "",
    support_success: str = "",
    support_error: str = "",
    transport_request_id: str = "",
    transport_import_id: str = "",
) -> HTMLResponse:

    resolved_profile_tab = profile_tab.strip().lower()
    if resolved_profile_tab not in {"pessoal", "morada", "treinamento"}:
        resolved_profile_tab = "pessoal"
    resolved_menu = resolve_menu_key_alias(menu)
    if not resolved_menu:
        resolved_menu = "home"
    # Capturado antes de _resolve_estruturas_navigation_context_v1 reescrever resolved_menu.
    settings_edit_request_origin_menu_v1 = _resolve_settings_edit_origin_menu_v1(resolved_menu)
    clean_settings_edit_key = resolve_menu_key_alias(settings_edit_key)
    clean_target_from_query = _normalize_card_target_v1(target)

    resolved_menu, resolved_admin_tab = _resolve_estruturas_navigation_context_v1(
        resolved_menu=resolved_menu,
        resolved_admin_tab=admin_tab.strip().lower(),
        settings_edit_key=clean_settings_edit_key,
        target=clean_target_from_query,
        sidebar_section_edit_key=sidebar_section_edit_key,
    )

    if resolved_menu == ESTRUTURAS_MENU_KEY_V1:
        if resolved_admin_tab not in {"contas", "sessoes", "departamentos", "mensagens"}:
            resolved_admin_tab = "contas"
    else:
        if resolved_admin_tab not in {"contas", "definicoes", "sessoes"} | set(ADMINISTRATIVO_TAB_TARGETS_V1):
            resolved_admin_tab = "entidade"
        if resolved_admin_tab == "definicoes":
            resolved_admin_tab = "contas"
    parsed_entity_edit_id: int | None = None
    clean_entity_edit_id = entity_edit_id.strip()
    if clean_entity_edit_id.isdigit():
        parsed_entity_edit_id = int(clean_entity_edit_id)
    parsed_user_edit_id: int | None = None
    clean_user_edit_id = user_edit_id.strip()
    if clean_user_edit_id.isdigit():
        parsed_user_edit_id = int(clean_user_edit_id)
    readonly_truthy_values = {"1", "true", "sim", "yes", "on"}
    entity_readonly_mode = (
        entity_view.strip().lower() in readonly_truthy_values
        and parsed_entity_edit_id is not None
    )
    user_readonly_mode = (
        user_view.strip().lower() in readonly_truthy_values
        and parsed_user_edit_id is not None
    )
    clean_settings_action = settings_action.strip().lower()
    if clean_settings_action not in {"toggle", "edit", "delete", "create"}:
        clean_settings_action = "edit"
    clean_settings_tab = settings_tab.strip().lower()
    if clean_settings_tab not in {
        "geral",
        "campos-config",
        "campos-adicionais",
        "campos-subsequentes",
        "sessoes-sidebar",
        "sessao",
    }:
        clean_settings_tab = ""

    # Memoria do pedido (cached_request): menus, funcoes e perfis leem-se uma vez, tambem depois deste bloco.
    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )
        selected_entity_id = get_session_entity_id(request)
        current_user_is_admin = is_admin_user(
            session, current_user["id"], current_user["login_email"]
        )
        entity_permissions = get_user_entity_permissions(
            session,
            current_user["id"],
            current_user["login_email"],
            selected_entity_id,
        )
        # Interface de administracao da entidade: owner ou admin de entidade legado (por funcao).
        current_user_is_entity_admin = is_entity_admin_v1(
            session, current_user["id"], current_user["login_email"], selected_entity_id
        )
        page_data = get_page_data(
            session,
            actor_user_id=current_user["id"],
            actor_login_email=current_user["login_email"],
            selected_entity_id=selected_entity_id,
        )
        # Objeto de autorizacao so restringe as telas de processo; as administrativas veem tudo.
        if resolved_menu in {"administrativo", "sessoes", "perfil_de_autorizacao", "funcoes_administrativas"}:
            for _row in page_data.get("sidebar_menu_settings") or []:
                if isinstance(_row, dict) and isinstance(_row.get("_objeto_full"), dict):
                    _row.update(_row.pop("_objeto_full"))
        visible_menu_keys = {
            str(raw_key or "").strip().lower()
            for raw_key in page_data.get("visible_sidebar_menu_keys", [])
            if str(raw_key or "").strip()
        }
        adam_can_administer = bool(
            current_user_is_entity_admin
            and not entity_permissions.get("support_read_only")
            and "administrativo" in visible_menu_keys
            and can_act_on_menu_v1(
                session, user_id=current_user["id"], entity_id=selected_entity_id,
                menu_key="administrativo", action="editar",
            )
        )
        if not adam_can_administer:
            for row in page_data.get("sidebar_menu_settings", []):
                if row.get("key") == "administrativo":
                    row["process_tabs"] = [
                        tab for tab in row.get("process_tabs", [])
                        if tab.get("target") != "#adam-settings-card"
                    ]
        # O browser desenha as abas a partir de process_tabs: aplica aqui a mesma restricao do servidor.
        admin_tabs_by_profile = administrativo_allowed_tabs_v1(
            session, entity_id=selected_entity_id, user_id=current_user["id"]
        )
        restrict_admin_process_tabs_v1(page_data.get("sidebar_menu_settings", []), admin_tabs_by_profile)
        # APPGENESIS_PAGE_HANDLER_ALLOW_MEU_PERFIL_V1_START
        # O menu "meu_perfil" e um processo especial que pode nao aparecer em
        # visible_sidebar_menu_keys, mas deve ser aceite quando vem no redirect
        # pos-save. Caso contrario, /users/new?menu=meu_perfil cai em Home.
        # Tambem permite menus nao visiveis se for retorno pos-save, para manter
        # o contexto de edicao.
        is_post_save_return = str(appgenesis_after_save or "").strip() == "1"
        if not visible_menu_keys:
            return HTMLResponse(
                "<!doctype html><meta charset='utf-8'><title>Sem acesso</title>"
                "<p>Sem acesso ao sistema. Contacte o administrador para atribuir uma função.</p>",
                status_code=403,
            )
        if (
            resolved_menu not in {"perfil", MENU_MEU_PERFIL_KEY}
            and resolved_menu not in visible_menu_keys
            and not is_post_save_return
        ):
            resolved_menu = "home"
        # APPGENESIS_PAGE_HANDLER_ALLOW_MEU_PERFIL_V1_END
        # Menu de um modulo tem ecra proprio: um endereco antigo ou do app com ?menu= vai para la.
        module_route = module_menu_route_v1(resolved_menu) if resolved_menu in visible_menu_keys else ""
        if module_route and not clean_settings_edit_key and not is_post_save_return:
            return RedirectResponse(url=module_route, status_code=status.HTTP_302_FOUND)
        menu_missing_actions_by_menu_v1 = _menu_missing_actions_by_menu_v1(
            session, request, set(visible_menu_keys) | {resolved_menu} if resolved_menu else set(visible_menu_keys)
        )
        menu_missing_actions_v1 = menu_missing_actions_by_menu_v1.get(resolved_menu, []) if resolved_menu else []

        # APPGENESIS_SESSOES_POST_SAVE_GUARD_V1_START
        # Se é um retorno pós-save de Sessões, limpar sidebar_section_edit_key antes de
        # qualquer uso. Garante que o card de edição não reabre mesmo que a URL ainda
        # contenha o parâmetro por algum motivo.
        if (
            is_post_save_return
            and resolved_menu == ESTRUTURAS_MENU_KEY_V1
            and resolved_admin_tab == "sessoes"
        ):
            sidebar_section_edit_key = ""
        # APPGENESIS_SESSOES_POST_SAVE_GUARD_V1_END

        user_personal_data = get_user_personal_data(session, current_user["id"], selected_entity_id)
        next_entity_number = get_next_entity_number(session)
        entity_edit_data = get_entity_edit_data(
            session,
            parsed_entity_edit_id,
            allowed_entity_ids=entity_permissions["allowed_entity_ids"],
        )
        entity_module_toggles = (
            list_entity_module_toggles_v1(session, parsed_entity_edit_id)
            if parsed_entity_edit_id is not None and entity_edit_data.get("id")
            else []
        )
        user_edit_data = get_user_edit_data(
            session,
            parsed_user_edit_id,
            allowed_entity_ids=entity_permissions["allowed_entity_ids"],
        )
        # Funcoes administrativas atribuidas ao utilizador em edicao (ativas da entidade dele; na aba
        # Administradores do sistema, as da entidade Owner).
        user_function_options: list[tuple[str, str]] = []
        user_function_selected: list[str] = []
        user_function_base: list[tuple[str, str, str]] = []
        _user_edit_entity_id = str(user_edit_data.get("entity_id") or "")
        if user_edit_data.get("id") and _user_edit_entity_id.isdigit():
            _functions_entity_id = user_functions_entity_id_v1(
                session, int(_user_edit_entity_id), admin_tab=resolved_admin_tab, entity_permissions=entity_permissions
            )
            user_function_options = list_assignable_functions_v1(
                session,
                _functions_entity_id,
                member_profiles_only=actor_manages_only_member_functions_v1(entity_permissions),
            )
            user_function_base = automatic_user_functions_v1(
                session, int(_user_edit_entity_id), int(user_edit_data["id"])
            )
            _assignable_keys = {key for key, _label in user_function_options}
            # Atribuidas mas fora desta lista: visiveis, so leitura (nao se retiram ao gravar).
            # Na aba Administradores do sistema so aparecem as funcoes da Owner: as locais da
            # entidade do utilizador (ex.: LEGADO) veem-se e gerem-se na aba Utilizador.
            if _functions_entity_id == int(_user_edit_entity_id):
                user_function_base += [
                    (key, label, "Só o administrador do sistema pode alterar")
                    for key, label in list_unmanaged_user_functions_v1(
                        session, int(_user_edit_entity_id), int(user_edit_data["id"]), _assignable_keys
                    )
                ]
            user_function_selected = [
                key
                for key in get_user_function_keys_v1(session, _functions_entity_id, int(user_edit_data["id"]))
                if key in _assignable_keys
            ]

        selected_entity_number: int | None = None
        if selected_entity_id is not None:
            _sel_entity_num = session.execute(
                select(Entity.entity_number)
                .where(Entity.id == selected_entity_id)
                .limit(1)
            ).scalar_one_or_none()
            selected_entity_number = _sel_entity_num

        # Lista de Sessoes: so as criadas pela entidade atual (as Default ficam so no menu lateral).
        active_sidebar_sections_v22, inactive_sidebar_sections_v22, sidebar_section_edit_data_v22 = _split_sidebar_sections_for_page_v22(
            page_data,
            sidebar_section_edit_key,
            list_owner_map=load_section_owner_map_v1(session),
            list_entity_number=resolve_entity_number_v1(session, get_session_entity_id(request)),
        )

        # APPGENESIS_SESSOES_CORRIGIR_ATIVOS_SPLIT_BACKEND_V26_START
        # Recalcula a separação diretamente da configuração normalizada.
        # Isto evita que o template receba a lista de ativos vazia quando houver fallback antigo.
        all_sidebar_sections_v26 = _resolve_sidebar_sections_from_page_data_v22(page_data)
        _list_owner_map_v26 = load_section_owner_map_v1(session)
        _list_entity_number_v26 = resolve_entity_number_v1(session, get_session_entity_id(request))
        all_sidebar_sections_v26 = [
            section
            for section in all_sidebar_sections_v26
            if is_section_listed_for_entity_v1(_list_owner_map_v26, section.get("key"), _list_entity_number_v26)
        ]
        
        if all_sidebar_sections_v26:
            active_sidebar_sections_v22 = [
                section
                for section in all_sidebar_sections_v26
                if _sidebar_section_is_active_for_page_v22(section)
            ]
            inactive_sidebar_sections_v22 = [
                section
                for section in all_sidebar_sections_v26
                if not _sidebar_section_is_active_for_page_v22(section)
            ]
        
            clean_sidebar_section_edit_key_v26 = str(sidebar_section_edit_key or "").strip().lower()
        
            if clean_sidebar_section_edit_key_v26:
                sidebar_section_edit_data_v22 = next(
                    (
                        dict(section)
                        for section in all_sidebar_sections_v26
                        if str(section.get("key") or "").strip().lower() == clean_sidebar_section_edit_key_v26
                    ),
                    sidebar_section_edit_data_v22,
                )
        # APPGENESIS_SESSOES_CORRIGIR_ATIVOS_SPLIT_BACKEND_V26_END

        # Sessoes criadas por legado: so a entidade criadora ve; so ela (ou o Owner, nas de sistema) gere.
        _owner_map_v1 = load_section_owner_map_v1(session)
        _creator_map_v1 = load_section_creator_map_v1(session)
        _is_tenant_owner_v1 = bool(page_data.get("current_user_can_manage_tenant_structure"))

        def _with_can_manage_v1(section: dict[str, Any]) -> dict[str, Any]:
            row = dict(section)
            row["can_manage"] = can_manage_section(
                _owner_map_v1, row.get("key"), selected_entity_number, _is_tenant_owner_v1
            )
            _creator_number_v1 = _creator_map_v1.get(str(row.get("key") or "").strip().lower())
            row["entity_number"] = session_entity_display_v1(_creator_number_v1, _is_tenant_owner_v1)
            return row

        active_sidebar_sections_v22 = [
            _with_can_manage_v1(section)
            for section in filter_sections_for_entity(
                active_sidebar_sections_v22, _owner_map_v1, selected_entity_number
            )
        ]
        inactive_sidebar_sections_v22 = [
            _with_can_manage_v1(section)
            for section in filter_sections_for_entity(
                inactive_sidebar_sections_v22, _owner_map_v1, selected_entity_number
            )
        ]
        if sidebar_section_edit_data_v22 and not is_section_visible_to_entity(
            _owner_map_v1, sidebar_section_edit_data_v22.get("key"), selected_entity_number
        ):
            sidebar_section_edit_data_v22 = None
    settings_edit_data: dict[str, Any] | None = None
    if clean_settings_edit_key:
        for row in page_data.get("sidebar_menu_settings", []):
            row_key = str(row.get("key", "")).strip().lower()
            if row_key == clean_settings_edit_key:
                settings_edit_data = dict(row)
                break

    if settings_edit_data is not None:
        # Campos do processo: Owner, ou a entidade que criou o menu (dona da linha), pode configurar.
        # Layout por campo (Configuracao dos campos): mapa key -> opcoes, usado no editor da linha.
        _header_map_v1 = settings_edit_data.get("process_visible_field_header_map") or {}
        for _field_v1 in settings_edit_data.get("process_additional_fields") or []:
            if not isinstance(_field_v1, dict) or str(_field_v1.get("field_type") or "") in {"header", "group"}:
                continue
            _field_key_v1 = str(_field_v1.get("key") or "").strip().lower()
            if _field_key_v1:
                _field_v1["header_key"] = str(
                    _field_v1.get("header_key") or _header_map_v1.get(_field_key_v1) or "__auto__"
                ).strip().lower()
        _group_by_owner_v1 = {
            str(rule.get("key") or "").strip().lower(): [
                str(k or "").strip().lower() for k in (rule.get("repeated_field_keys") or [])
            ]
            for rule in (settings_edit_data.get("process_quantity_fields") or [])
            if isinstance(rule, dict) and str(rule.get("mode") or "") == "multiply"
        }
        # Regra do grupo de cada campo (mult_<campo> ou regra antiga cujo 1.o campo e ele).
        _rule_key_by_owner_v1 = {
            str(item.get("key") or "").strip().lower(): resolve_multiply_group_rule_key_v1(
                settings_edit_data.get("process_quantity_fields"), item.get("key")
            )
            for item in (settings_edit_data.get("process_additional_fields") or [])
            if isinstance(item, dict) and str(item.get("key") or "").strip()
        }
        # Exibir na lista: campos que hoje sao colunas da lista (configuradas ou as do padrao).
        _list_column_keys_v1 = {
            str(column.get("field_key") or "").strip().lower()
            for column in (settings_edit_data.get("process_list_columns") or [])
            if isinstance(column, dict) and str(column.get("source_kind") or "") == "field"
        }
        from appgenesis.services.message_purposes import text_binding, text_purposes

        purpose_options = text_purposes(
            clean_settings_edit_key, settings_edit_data.get("process_additional_fields") or [], _header_map_v1
        )
        settings_edit_data["message_purposes"] = purpose_options
        settings_edit_data["process_field_layout_map"] = {
            str(item.get("key") or ""): {
                "field_type": str(item.get("field_type") or ""),
                "occupation": str(item.get("occupation") or "normal"),
                "row_size": int(item.get("row_size") or 0),
                "allow_negative": bool(item.get("allow_negative")),
                "use_entity_calendar": bool(item.get("use_entity_calendar")),
                "state_after": bool(item.get("state_after")),
                "keep_order": bool(item.get("keep_order")),
                "auto_fill": str(item.get("auto_fill") or ""),
                "list_badge_rules": list(item.get("list_badge_rules") or []),
                "message_purpose": text_binding(item) if purpose_options else "",
                "field_group": str(item.get("field_group") or ""),
                "list_column": str(item.get("key") or "").strip().lower() in _list_column_keys_v1,
                "header_key": str(_header_map_v1.get(str(item.get("key") or "")) or ""),
                "multiply_quantity_field": next(
                    (
                        str(rule.get("quantity_field_key") or "")
                        for rule in (settings_edit_data.get("process_quantity_fields") or [])
                        if isinstance(rule, dict)
                        and str(rule.get("key") or "") == _rule_key_by_owner_v1.get(str(item.get("key") or "").strip().lower(), "")
                    ),
                    "",
                ),
                "multiply_group_fields": [
                    k for k in _group_by_owner_v1.get(_rule_key_by_owner_v1.get(str(item.get("key") or "").strip().lower(), ""), [])
                    if k != str(item.get("key") or "").strip().lower()
                ],
                "multiply_read_only": any(
                    isinstance(rule, dict)
                    and str(rule.get("key") or "") == _rule_key_by_owner_v1.get(str(item.get("key") or "").strip().lower(), "")
                    and str(rule.get("read_only_source") or "") != ""
                    for rule in (settings_edit_data.get("process_quantity_fields") or [])
                ),
                "multiply_readonly_fields": next(
                    (
                        list(rule.get("read_only_fields") or [])
                        for rule in (settings_edit_data.get("process_quantity_fields") or [])
                        if isinstance(rule, dict)
                        and str(rule.get("key") or "") == _rule_key_by_owner_v1.get(str(item.get("key") or "").strip().lower(), "")
                    ),
                    [],
                ),
                "multiply_unique_fields": next(
                    (
                        list(rule.get("unique_fields") or [])
                        for rule in (settings_edit_data.get("process_quantity_fields") or [])
                        if isinstance(rule, dict)
                        and str(rule.get("key") or "") == _rule_key_by_owner_v1.get(str(item.get("key") or "").strip().lower(), "")
                    ),
                    [],
                ),
            }
            for item in (settings_edit_data.get("process_additional_fields") or [])
            if isinstance(item, dict) and item.get("key") and str(item.get("field_type") or "") not in {"header", "group"}
        }
        # Grupos (dentro da aba) do processo: opcoes do campo Grupo na Configuracao dos campos.
        settings_edit_data["process_field_group_options"] = [
            {"key": str(item.get("key") or ""), "label": str(item.get("label") or item.get("key") or "")}
            for item in (settings_edit_data.get("process_additional_fields") or [])
            if isinstance(item, dict) and item.get("key") and str(item.get("field_type") or "") == "group"
        ]
        # Valor acionador: campo lista mostra as opcoes existentes; Botao (flag) mostra o estado marcado (valor 1).
        from appgenesis.services.profile import resolve_field_list_options_v1 as _resolve_list_options_v1

        settings_edit_data["process_field_value_options_map"] = {
            str(item.get("key") or ""): (
                [{"key": "1", "label": "Ativo"}]
                if str(item.get("field_type") or "") == "flag"
                else [
                    {
                        "key": str(option.get("value") or ""),
                        "label": str(option.get("label") or option.get("value") or ""),
                    }
                    for option in _resolve_list_options_v1(
                        current_menu_key=clean_settings_edit_key,
                        field_definition=item,
                        sidebar_menu_settings=page_data.get("sidebar_menu_settings") or [],
                    )
                    if str(option.get("value") or "").strip()
                ]
            )
            for item in (settings_edit_data.get("process_additional_fields") or [])
            if isinstance(item, dict) and item.get("key") and str(item.get("field_type") or "") in {"list", "flag"}
        }
        settings_edit_data["can_configure_process_fields"] = bool(
            page_data.get("current_user_can_manage_tenant_structure")
            or can_configure_menu_fields_v1(settings_edit_data, selected_entity_id)
        )
        # Aba "Sessao": opcoes = secoes ativas da barra lateral; atual = sidebar_section do menu.
        settings_edit_data["session_options"] = [
            {"key": str(section.get("key") or ""), "label": str(section.get("label") or section.get("key") or "")}
            for section in filter_sections_for_entity(
                _resolve_sidebar_sections_from_page_data_v22(page_data) or [],
                load_section_owner_map_v1(session),
                selected_entity_number,
            )
            if _sidebar_section_is_active_for_page_v22(section)
        ]
        # Fonte "Sessoes ativas": Sessao > Menu (processo da sessao) > Cabecalhos (campos tipo Cabecalho).
        _session_menus_v1: dict[str, list[dict[str, str]]] = {}
        _menu_headers_v1: dict[str, list[dict[str, str]]] = {}
        _menu_labels_v1: dict[str, str] = {}
        for _row_v1 in page_data.get("sidebar_menu_settings", []):
            _menu_key_v1 = str(_row_v1.get("key") or "").strip().lower()
            _section_key_v1 = str(_row_v1.get("sidebar_section_key") or _row_v1.get("sidebar_section") or "").strip().lower()
            _row_fields_v1 = _row_v1.get("process_additional_fields")
            if not _menu_key_v1 or not _section_key_v1 or not isinstance(_row_fields_v1, list):
                continue
            _headers_v1 = [
                {"key": str(f.get("key") or ""), "label": str(f.get("label") or f.get("key") or "")}
                for f in _row_fields_v1
                if isinstance(f, dict) and str(f.get("field_type") or "") == "header" and f.get("key")
            ]
            _menu_labels_v1[_menu_key_v1] = str(_row_v1.get("label") or _menu_key_v1)
            _menu_headers_v1[_menu_key_v1] = _headers_v1
            _session_menus_v1.setdefault(_section_key_v1, []).append(
                {"key": _menu_key_v1, "label": _menu_labels_v1[_menu_key_v1]}
            )
        settings_edit_data["process_session_source_map"] = {
            "sessions": settings_edit_data.get("session_options") or [],
            "menus": _session_menus_v1,
            "headers": _menu_headers_v1,
            "menu_labels": _menu_labels_v1,
        }
        settings_edit_data["session_current_key"] = str(
            _load_menu_config(session, clean_settings_edit_key).get(MENU_CONFIG_SIDEBAR_SECTION_KEY) or ""
        )
        from appgenesis.services.sidebar_icon_catalog import ICON_CATALOG

        settings_edit_data["icon_options"] = [
            {
                "key": key,
                "label": str(entry["label"]),
                "search": " ".join([str(entry["label"]), key, *entry["keywords"]]).lower(),
            }
            for key, entry in ICON_CATALOG.items()
        ]
        settings_edit_data["icon_current_key"] = str(
            _load_menu_config(session, clean_settings_edit_key).get("sidebar_icon") or ""
        )

    process_list_source_menus_v1 = get_process_list_source_menus_v1(
        session,
        selected_entity_id,
    )
    process_list_source_subprocess_map_v1 = get_process_list_source_subprocess_map_v1(
        list(get_sidebar_menu_settings(session, active_entity_id=selected_entity_id)),
        process_list_source_menus_v1,
    )

    initial_target_query_edit_params_v1 = {
        "sidebar_section_edit_key": sidebar_section_edit_key,
        "auth_profile_edit_key": auth_profile_edit_key,
    }

    initial_menu_target, initial_dynamic_process_section = _resolve_initial_menu_target(
        resolved_menu=resolved_menu,
        resolved_profile_tab=resolved_profile_tab,
        resolved_admin_tab=resolved_admin_tab,
        settings_edit_key=clean_settings_edit_key,
        can_manage_tenant_structure=bool(entity_permissions.get("can_manage_tenant_structure", entity_permissions.get("can_manage_all_entities", False))),
        sidebar_menu_settings=list(page_data.get("sidebar_menu_settings", [])),
        query_edit_params=initial_target_query_edit_params_v1,
    )

    # APPGENESIS_PAGE_HANDLER_POST_SAVE_CONTEXT_V1_START
    clean_profile_section_from_query = str(profile_section or "").strip().lower()
    clean_dynamic_section_from_query = str(
        dynamic_process_section or section_key or ""
    ).strip()

    if clean_target_from_query:
        initial_menu_target = clean_target_from_query

    if resolved_menu == "servicos_e_suporte" and support_ticket:
        initial_menu_target = "#suporte-discussao-card"

    if resolved_menu == MENU_MEU_PERFIL_KEY:
        initial_menu_target = "#perfil-pessoal-card"

    if clean_dynamic_section_from_query:
        initial_dynamic_process_section = clean_dynamic_section_from_query

    if resolved_menu == ESTRUTURAS_MENU_KEY_V1 and resolved_admin_tab == "sessoes":
        if str(sidebar_section_edit_key or "").strip():
            initial_menu_target = "#admin-sidebar-sections-form-card"
        else:
            initial_menu_target = "#admin-sidebar-sections-card"
        initial_dynamic_process_section = ""
        clean_dynamic_section_from_query = ""

    is_post_save_return = str(appgenesis_after_save or "").strip() == "1"
    # APPGENESIS_PAGE_HANDLER_POST_SAVE_CONTEXT_V1_END

    # APPGENESIS_ADMIN_SUBPROCESS_STATE_SESSOES_V2_START
    admin_subprocess_state_v2 = None
    # Sessoes/Menu/Departamentos: acesso pela funcao (menu sessoes), nao por tipo fixo de utilizador.
    _sessoes_access_v1 = current_user_is_admin or can_act_on_menu_v1(
        session,
        user_id=current_user["id"],
        entity_id=get_session_entity_id(request),
        menu_key=MENU_SESSOES_KEY_V1,
        action="exibir",
    )

    if _sessoes_access_v1:
        sessoes_subprocess_config_v2 = lock_visibility_scope_field_v1(
            get_admin_subprocess_config("sessoes"),
            get_entity_profile_scope_v1(session, get_session_entity_id(request)),
        )
        # Nº DA ENTIDADE: na criacao = entidade atual; na edicao = entidade que criou a sessao.
        _sessao_edit_key_v2 = str(sidebar_section_edit_key or "").strip().lower() if resolved_admin_tab == "sessoes" else ""
        if _sessao_edit_key_v2:
            _sessao_entity_number_v2 = load_section_creator_map_v1(session).get(_sessao_edit_key_v2)
        else:
            _sessao_entity_number_v2 = selected_entity_number
        sessoes_subprocess_config_v2 = with_session_entity_number_v1(
            sessoes_subprocess_config_v2,
            session_entity_display_v1(_sessao_entity_number_v2, bool(page_data.get("current_user_can_manage_tenant_structure"))),
        )

        if sessoes_subprocess_config_v2 is not None:
            all_sidebar_sections_for_subprocess_v2 = list(active_sidebar_sections_v22 or []) + list(inactive_sidebar_sections_v22 or [])
            clean_sidebar_section_edit_key_v2 = str(sidebar_section_edit_key or "").strip() if resolved_admin_tab == "sessoes" else ""

            admin_subprocess_state_v2 = build_admin_subprocess_state(
                rotulos=page_data.get("rotulos_subprocessos"),
                config=sessoes_subprocess_config_v2,
                rows=all_sidebar_sections_for_subprocess_v2,
                edit_key=clean_sidebar_section_edit_key_v2,
                success=success if resolved_admin_tab == "sessoes" else "",
                error=error if resolved_admin_tab == "sessoes" else "",
                menu_key=ESTRUTURAS_MENU_KEY_V1,
                return_url="/users/new?menu=sessoes&admin_tab=sessoes&sidebar_sections_tab=sessoes&target=admin-sidebar-sections-card#admin-sidebar-sections-card",
                sidebar_menu_settings=list(page_data.get("sidebar_menu_settings") or []),
                visible_sidebar_menu_keys=visible_menu_keys,
                menu_process_history_map=dict(page_data.get("menu_process_history_map") or {}),
                active_entity_id=selected_entity_id,
            )
    # APPGENESIS_ADMIN_SUBPROCESS_STATE_SESSOES_V2_END

    auth_profile_subprocess_state_v1 = None

    # A aba vive no Administrativo e a navegacao entre menus e client-side: o estado tem de ser
    # renderizado sempre que o utilizador ve o Administrativo, nao so quando a pagina abre nele.
    auth_profile_menu_visible = (
        resolved_menu in {"perfil_de_autorizacao", "administrativo"}
        or bool({"perfil_de_autorizacao", "administrativo"} & set(visible_menu_keys))
    )
    auth_profile_context_menu_v1 = (
        "perfil_de_autorizacao" if resolved_menu == "perfil_de_autorizacao" else "administrativo"
    )

    if auth_profile_menu_visible:
        auth_profile_subprocess_config_v1 = get_admin_subprocess_config("perfil_de_autorizacao")

        if auth_profile_subprocess_config_v1 is not None and auth_profile_subprocess_config_v1.enabled:
            try:
                clean_auth_profile_edit_key_v1 = (
                    str(auth_profile_edit_key or "").strip()
                    if resolved_menu in {"perfil_de_autorizacao", "administrativo"}
                    else ""
                )
                # Sucesso (criar ou editar) volta sempre a lista; erros mantem o formulario via profile_handlers.
                auth_profile_return_target_v1 = "#auth-profile-card"
                auth_profile_return_url_v1 = _build_auth_profile_return_url_v1(
                    sidebar_menu_settings=list(page_data.get("sidebar_menu_settings", [])),
                    dynamic_process_section=clean_dynamic_section_from_query,
                    target=auth_profile_return_target_v1,
                    menu=auth_profile_context_menu_v1,
                )
                auth_profile_entity_context_v1 = build_auth_profile_entity_context_v1(
                    session,
                    selected_entity_id=entity_permissions.get("selected_entity_id"),
                    permissions=entity_permissions,
                )
                auth_profile_repo_v1 = AuthorizationProfileAdminRepository(
                    auth_profile_subprocess_config_v1
                )
                # A lista mostra so os perfis da propria entidade: os Default herdados da 1000
                # continuam a valer no acesso (via funcoes), mas nao aparecem aqui.
                auth_profile_rows_v1 = [
                    row
                    for row in auth_profile_repo_v1.list_rows(
                        session,
                        context={
                            "user_id": current_user["id"],
                            "entity_number": auth_profile_entity_context_v1.get(
                                "selected_entity_number",
                                "",
                            ),
                        },
                    )
                    if not row.get("inherited")
                ]
                from appgenesis.services.profile import (
                    resolve_active_menu_options_v1,
                    resolve_active_session_options_v1,
    resolve_auth_object_options_v1,
    resolve_auth_hidden_tab_options_v1,
                    resolve_auth_tab_options_v1,
                )

                # Objeto de autorizacao: campos do processo de cada Cabecalho (aba).
                _object_options_v1, _object_groups_v1 = resolve_auth_object_options_v1(
                    _auth_object_rows_v1(session, page_data.get("sidebar_menu_settings") or []),
                    [option["value"] for option in resolve_auth_tab_options_v1(page_data.get("sidebar_menu_settings") or [])],
                )
                # Definicao da origem so mostra sessoes que tem menus na entidade atual (Owner: so as suas).
                _menu_sections_v1 = {
                    option["section"]
                    for option in resolve_active_menu_options_v1(page_data.get("sidebar_menu_settings") or [])
                }
                _hidden_tab_options_v1, _hidden_tab_groups_v1 = resolve_auth_hidden_tab_options_v1(
                    _auth_object_rows_v1(session, page_data.get("sidebar_menu_settings") or []),
                    [option["value"] for option in resolve_auth_tab_options_v1(page_data.get("sidebar_menu_settings") or [])],
                )
                auth_profile_subprocess_config_v1 = build_auth_profile_config_for_context_v1(
                    auth_profile_subprocess_config_v1,
                    auth_profile_entity_context_v1,
                    session_options=[
                        (option["value"], option["label"])
                        for option in resolve_active_session_options_v1(
                            page_data.get("sidebar_menu_settings") or []
                        )
                        if option["value"] in _menu_sections_v1
                    ],
                    menu_options=[
                        (option["value"], option["label"])
                        for option in resolve_active_menu_options_v1(
                            page_data.get("sidebar_menu_settings") or []
                        )
                    ],
                    menu_option_groups=[
                        (option["value"], option["section"])
                        for option in resolve_active_menu_options_v1(
                            page_data.get("sidebar_menu_settings") or []
                        )
                    ],
                    tab_options=[
                        (option["value"], option["label"])
                        for option in resolve_auth_tab_options_v1(
                            page_data.get("sidebar_menu_settings") or []
                        )
                    ],
                    tab_option_groups=[
                        (option["value"], option["menu"])
                        for option in resolve_auth_tab_options_v1(
                            page_data.get("sidebar_menu_settings") or []
                        )
                    ],
                    object_options=_object_options_v1,
                    object_option_groups=_object_groups_v1,
                    hidden_tab_options=_hidden_tab_options_v1,
                    hidden_tab_option_groups=_hidden_tab_groups_v1,
                )
                # Rotulos legiveis para as colunas de origem do perfil (Definicao, Menu, Cabecalho, Autorizacao).
                _auth_session_labels_v1 = {o["value"]: o["label"] for o in resolve_active_session_options_v1(page_data.get("sidebar_menu_settings") or [])}
                _auth_menu_labels_v1 = {o["value"]: o["label"] for o in resolve_active_menu_options_v1(page_data.get("sidebar_menu_settings") or [])}
                _auth_tab_labels_v1 = {o["value"]: o["label"] for o in resolve_auth_tab_options_v1(page_data.get("sidebar_menu_settings") or [])}
                for _auth_row_v1 in auth_profile_rows_v1:
                    _auth_row_v1["session_origin_label"] = _auth_session_labels_v1.get(_auth_row_v1.get("session_origin"), _auth_row_v1.get("session_origin") or "")
                    _auth_row_v1["menu_origin_label"] = _auth_menu_labels_v1.get(_auth_row_v1.get("menu_origin"), _auth_row_v1.get("menu_origin") or "")
                    _auth_row_v1["tab_origin_label"] = _auth_tab_labels_v1.get(_auth_row_v1.get("tab_origin"), _auth_row_v1.get("tab_origin") or "")
                    _auth_row_v1["authorization_label"] = actions_label(_auth_row_v1.get("authorization_level"))
                auth_profile_subprocess_config_v1 = lock_visibility_scope_field_v1(
                    auth_profile_subprocess_config_v1,
                    get_entity_profile_scope_v1(session, get_session_entity_id(request)),
                )
                auth_profile_subprocess_state_v1 = build_admin_subprocess_state(
                    rotulos=page_data.get("rotulos_subprocessos"),
                    config=auth_profile_subprocess_config_v1,
                    rows=auth_profile_rows_v1,
                    edit_key=clean_auth_profile_edit_key_v1,
                    menu_key=auth_profile_context_menu_v1,
                    return_url=auth_profile_return_url_v1,
                    success=profile_success if resolved_menu == "perfil_de_autorizacao" else "",
                    error=profile_error if resolved_menu == "perfil_de_autorizacao" else "",
                    sidebar_menu_settings=list(page_data.get("sidebar_menu_settings") or []),
                    visible_sidebar_menu_keys=visible_menu_keys,
                    menu_process_history_map=dict(page_data.get("menu_process_history_map") or {}),
                    active_entity_id=selected_entity_id,
                )
                # Copiar: abre o formulario de criacao ja preenchido com os dados do perfil de origem.
                clean_auth_profile_copy_key_v1 = str(auth_profile_copy_key or "").strip().lower()
                if clean_auth_profile_copy_key_v1 and not auth_profile_subprocess_state_v1.is_editing:
                    copy_row_v1 = find_admin_subprocess_row(
                        auth_profile_rows_v1,
                        auth_profile_subprocess_config_v1,
                        clean_auth_profile_copy_key_v1,
                    )
                    if copy_row_v1:
                        auth_profile_subprocess_state_v1 = _dataclass_replace(
                            auth_profile_subprocess_state_v1,
                            prefill_values={
                                key: copy_row_v1.get(key, "")
                                for key in (
                                    "session_origin",
                                    "menu_origin",
                                    "tab_origin",
                                    "authorization_level",
                                    "visibility_scope_mode",
                                    "status",
                                )
                            },
                        )
            except Exception:
                auth_profile_subprocess_state_v1 = None

    # Funcoes administrativas: mesma tela do Perfil de autorizacao (lista, criar, editar, copiar, eliminar).
    funcoes_subprocess_state_v1 = None
    if resolved_menu == "administrativo" or "administrativo" in visible_menu_keys:
        funcoes_config_v1 = get_admin_subprocess_config("funcoes_administrativas")
        if funcoes_config_v1 is not None and funcoes_config_v1.enabled:
            try:
                from appgenesis.admin_subprocesses.repositories.functions_repository import (
                    FunctionsAdminRepository,
                    build_hidden_rules_source_v1,
                    list_active_profile_options,
                    organization_options,
                )
                from appgenesis.admin_subprocesses.service import find_admin_subprocess_row as _find_row_v1

                clean_funcoes_edit_key_v1 = str(functions_edit_key or "").strip().lower()
                funcoes_return_url_v1 = "/users/new?menu=administrativo&admin_tab=funcoes_administrativas&target=funcoes-administrativas-card#funcoes-administrativas-card"
                funcoes_entity_context_v1 = build_auth_profile_entity_context_v1(
                    session,
                    selected_entity_id=entity_permissions.get("selected_entity_id"),
                    permissions=entity_permissions,
                )
                funcoes_rows_v1 = FunctionsAdminRepository(funcoes_config_v1).list_rows(
                    session, {"entity_id": selected_entity_id}
                )
                funcoes_profile_options_v1 = list_active_profile_options(
                    session,
                    get_admin_subprocess_config("perfil_de_autorizacao"),
                    user_id=current_user["id"],
                    entity_number=funcoes_entity_context_v1.get("selected_entity_number", ""),
                )
                funcoes_config_v1 = build_auth_profile_config_for_context_v1(
                    funcoes_config_v1,
                    funcoes_entity_context_v1,
                    authorization_profile_options=funcoes_profile_options_v1,
                    # Perfil no sistema das funcoes: lista sem Owner (regra do save_row).
                    system_profile_options=[
                        option
                        for option in load_system_profile_options_v1(session)
                        if option[0] != "owner"
                    ],
                    # Modulo da funcao: so o Owner na entidade 1000 (lista de app_modules, A-Z).
                    module_options=(
                        [("", "—"), *list_configurable_modules_v1(session)]
                        if pode_gerir_modulos_v1(
                            session,
                            selected_entity_id,
                            bool(entity_permissions.get("can_manage_tenant_structure")),
                        )
                        else None
                    ),
                )
                # Editor de Campos ocultos: lista de processos e campos (dados do menu, por entidade).
                _hidden_rules_source_v1 = build_hidden_rules_source_v1(
                    get_sidebar_menu_settings(session, active_entity_id=selected_entity_id)
                )
                organization_choices = organization_options(session, selected_entity_id)
                funcoes_config_v1 = _dataclass_replace(
                    funcoes_config_v1,
                    fields=tuple(
                        _dataclass_replace(field, source_json=_hidden_rules_source_v1)
                        if field.key == "hidden_field_rules"
                        else _dataclass_replace(field, options=organization_choices[field.key])
                        if field.key in organization_choices
                        else field
                        for field in funcoes_config_v1.fields
                    ),
                )
                funcoes_config_v1 = lock_visibility_scope_field_v1(
                    funcoes_config_v1,
                    get_entity_profile_scope_v1(session, get_session_entity_id(request)),
                )
                funcoes_subprocess_state_v1 = build_admin_subprocess_state(
                    rotulos=page_data.get("rotulos_subprocessos"),
                    config=funcoes_config_v1,
                    rows=funcoes_rows_v1,
                    edit_key=clean_funcoes_edit_key_v1,
                    menu_key="administrativo",
                    return_url=funcoes_return_url_v1,
                    success=profile_success if resolved_menu == "administrativo" else "",
                    error=profile_error if resolved_menu == "administrativo" else "",
                    sidebar_menu_settings=list(page_data.get("sidebar_menu_settings") or []),
                    visible_sidebar_menu_keys=visible_menu_keys,
                    menu_process_history_map=dict(page_data.get("menu_process_history_map") or {}),
                    active_entity_id=selected_entity_id,
                )
                clean_funcoes_copy_key_v1 = str(functions_copy_key or "").strip().lower()
                if clean_funcoes_copy_key_v1 and not funcoes_subprocess_state_v1.is_editing:
                    copy_row_funcoes_v1 = _find_row_v1(funcoes_rows_v1, funcoes_config_v1, clean_funcoes_copy_key_v1)
                    if copy_row_funcoes_v1:
                        funcoes_subprocess_state_v1 = _dataclass_replace(
                            funcoes_subprocess_state_v1,
                            prefill_values={
                                key: copy_row_funcoes_v1.get(key, "")
                                for key in ("visibility_scope_mode", "status")
                            },
                        )
            except Exception:
                funcoes_subprocess_state_v1 = None

    # Departamentos (Sistema > Definições > Departamentos): lista, criar, editar e eliminar.
    departamentos_subprocess_state_v1 = None
    if resolved_menu == "sessoes" or "sessoes" in visible_menu_keys:
        departamentos_config_v1 = get_admin_subprocess_config("departamentos")
        if departamentos_config_v1 is not None and departamentos_config_v1.enabled:
            try:
                from appgenesis.admin_subprocesses.repositories.departments_repository import (
                    DepartmentsAdminRepository,
                )

                clean_departments_edit_key_v1 = str(departments_edit_key or "").strip()
                departamentos_return_url_v1 = (
                    "/users/new?menu=sessoes&admin_tab=departamentos"
                    "&target=departamentos-card#departamentos-card"
                )
                departamentos_rows_v1 = DepartmentsAdminRepository(departamentos_config_v1).list_rows(
                    session,
                    {"entity_id": selected_entity_id},
                )
                departamentos_subprocess_state_v1 = build_admin_subprocess_state(
                    rotulos=page_data.get("rotulos_subprocessos"),
                    config=departamentos_config_v1,
                    rows=departamentos_rows_v1,
                    edit_key=clean_departments_edit_key_v1,
                    menu_key="sessoes",
                    return_url=departamentos_return_url_v1,
                    success=profile_success if resolved_menu == "sessoes" else "",
                    error=profile_error if resolved_menu == "sessoes" else "",
                    sidebar_menu_settings=list(page_data.get("sidebar_menu_settings") or []),
                    visible_sidebar_menu_keys=visible_menu_keys,
                    menu_process_history_map=dict(page_data.get("menu_process_history_map") or {}),
                    active_entity_id=selected_entity_id,
                )
            except Exception:
                departamentos_subprocess_state_v1 = None

    # APPGENESIS_ADMIN_SUBPROCESS_STATE_MENU_V1_START
    admin_subprocess_menu_state_v1 = None

    if _sessoes_access_v1:
        menu_subprocess_config_v1 = lock_visibility_scope_field_v1(
            get_admin_subprocess_config("menu"),
            get_entity_profile_scope_v1(session, get_session_entity_id(request)),
        )

        if menu_subprocess_config_v1 is not None and menu_subprocess_config_v1.enabled:
            try:
                from appgenesis.admin_subprocesses.repositories.menu_repository import MenuAdminRepository

                _menu_repo_v1 = MenuAdminRepository(menu_subprocess_config_v1)
                _menu_rows_v1 = _menu_repo_v1.list_rows(session, context={"entity_number": selected_entity_number})
                _menu_return_url_v1 = (
                    "/users/new?menu=sessoes&admin_tab=contas"
                    "&target=menu-subprocess-card-active#menu-subprocess-card-active"
                )
                admin_subprocess_menu_state_v1 = build_admin_subprocess_state(
                    rotulos=page_data.get("rotulos_subprocessos"),
                    config=menu_subprocess_config_v1,
                    rows=_menu_rows_v1,
                    edit_key="",
                    menu_key=ESTRUTURAS_MENU_KEY_V1,
                    return_url=_menu_return_url_v1,
                    success=success if resolved_admin_tab == "contas" else "",
                    error=error if resolved_admin_tab == "contas" else "",
                    sidebar_menu_settings=list(page_data.get("sidebar_menu_settings") or []),
                )
            except Exception:
                admin_subprocess_menu_state_v1 = None
    # APPGENESIS_ADMIN_SUBPROCESS_STATE_MENU_V1_END

    # APPGENESIS_ADMIN_SUBPROCESS_STATE_ENTIDADE_V1_START
    def _normalize_user_rows_v1(rows: list[dict]) -> list[dict]:
        result = []
        for row in rows:
            r = dict(row)
            en = r.get("entity_number")
            r["entity_number"] = str(en) if en is not None else "-"
            r["entity_number_sort_value"] = str(en) if en is not None else ""
            result.append(r)
        return result

    admin_subprocess_entity_state = None
    _rotulos_v1 = page_data.get("rotulos_subprocessos") or {}
    # Utilizador = so sistema local; Administradores do sistema = perfil Legado (so owner).
    _is_owner_actor_v1 = bool(page_data.get("current_user_can_manage_all_entities"))
    admin_subprocess_user_state = AdminSubprocessState(
        config=apply_rotulos_v1(UTILIZADOR_CONFIG, _rotulos_v1),
        active_rows=_normalize_user_rows_v1(page_data.get("active_created_users", [])),
        inactive_rows=_normalize_user_rows_v1(page_data.get("inactive_users", [])),
        return_url="/users/new?menu=administrativo&admin_tab=utilizador#create-user-card",
    )
    admin_subprocess_system_admin_state = None
    if _is_owner_actor_v1:
        admin_subprocess_system_admin_state = AdminSubprocessState(
            config=apply_rotulos_v1(ADMIN_SISTEMA_CONFIG, _rotulos_v1),
            active_rows=_normalize_user_rows_v1(page_data.get("system_admin_active_users", [])),
            inactive_rows=_normalize_user_rows_v1(page_data.get("system_admin_inactive_users", [])),
            return_url="/users/new?menu=administrativo&admin_tab=admin_sistema#system-admins-card",
        )

    if bool(entity_permissions.get("can_manage_tenant_structure", entity_permissions.get("can_manage_all_entities", False))):
        admin_subprocess_entity_state = AdminSubprocessState(
            config=apply_rotulos_v1(ENTIDADE_CONFIG, _rotulos_v1),
            active_rows=list(page_data.get("recent_entities", [])),
            inactive_rows=list(page_data.get("inactive_entities", [])),
            return_url="/users/new?menu=administrativo&admin_tab=entidade#recent-entities-card",
        )
    # APPGENESIS_ADMIN_SUBPROCESS_STATE_ENTIDADE_V1_END

    # APPGENESIS_RESOLVE_SUBMENU_TABS_V1_START
    initial_menu_tabs = []
    active_tab_index = 0
    
    clean_menu_key = resolve_menu_key_alias(resolved_menu)
    sidebar_menu_settings = list(page_data.get("sidebar_menu_settings", []))
    
    resolved_tabs_config = resolve_process_tabs_v1(clean_menu_key, sidebar_menu_settings)
    # Aba Entidade (Administrativo) so para o owner do sistema; restantes perfis nao veem.
    if clean_menu_key == "administrativo" and not page_data.get("current_user_can_manage_tenant_structure"):
        resolved_tabs_config = [t for t in resolved_tabs_config if t.key != "entidade"]
    # Administradores do sistema so para o owner.
    if clean_menu_key == "administrativo" and not page_data.get("current_user_can_manage_all_entities"):
        resolved_tabs_config = [t for t in resolved_tabs_config if t.key != LEGACY_ADMIN_TAB_KEY]
    if clean_menu_key == "administrativo":
        # Perfis com Cabecalho concreto: so essas abas (o separador Adam so se o perfil o der).
        admin_tabs_allowed = administrativo_allowed_tabs_v1(
            session, entity_id=selected_entity_id, user_id=current_user["id"]
        )
        if admin_tabs_allowed is not None:
            resolved_tabs_config = [t for t in resolved_tabs_config if t.key in admin_tabs_allowed]
        if not adam_can_administer and not (admin_tabs_allowed is not None and "adam" in admin_tabs_allowed):
            resolved_tabs_config = [t for t in resolved_tabs_config if t.key != "adam"]
    initial_menu_tabs = [t.to_dict() for t in resolved_tabs_config]
    
    if initial_menu_tabs:
        active_tab_index = _resolve_active_tab_index_v1(
            menu_key=clean_menu_key,
            initial_menu_tabs=initial_menu_tabs,
            initial_menu_target=initial_menu_target,
            initial_dynamic_process_section=initial_dynamic_process_section,
            initial_admin_tab=resolved_admin_tab,
        )
        active_tab = initial_menu_tabs[active_tab_index]
        initial_dynamic_process_section = active_tab.get("dynamic_process_section", "")
        preserve_explicit_editor_target_v1 = bool(
            clean_settings_edit_key
            and clean_menu_key in {"administrativo", ESTRUTURAS_MENU_KEY_V1}
            and _normalize_card_target_v1(initial_menu_target) == "#settings-menu-edit-card"
        )
        # Meus dados usa sempre #perfil-pessoal-card: as abas apontam para o card generico de processo,
        # que pintaria "Processo" no first paint e esconderia o cartao de Meus dados.
        if not preserve_explicit_editor_target_v1 and clean_menu_key != MENU_MEU_PERFIL_KEY and not (
            clean_menu_key == "perfil_de_autorizacao"
            and _normalize_authorization_profile_target_v1(initial_menu_target)
        ):
            initial_menu_target = active_tab.get("target")

    active_menu_label = ""
    active_menu_is_list_process = False
    for setting in sidebar_menu_settings:
        if setting.get("key") == clean_menu_key:
            active_menu_label = setting.get("label")
            active_menu_is_list_process = bool(setting.get("is_list_process", False))
            break
            
    if not active_menu_label:
        if clean_menu_key == "home":
            active_menu_label = "Home"
        elif clean_menu_key == "meu_perfil":
            active_menu_label = "Meu perfil"
        else:
            active_menu_label = clean_menu_key.replace("_", " ").title()
    # APPGENESIS_RESOLVE_SUBMENU_TABS_V1_END

    support_context_v1 = build_support_context(
        session,
        entity_id=selected_entity_id,
        is_owner=bool(entity_permissions.get("can_manage_tenant_structure")),
        selected_ticket_id=support_ticket,
    )
    support_context_v1.update(
        build_entity_links_context(
            session,
            entity_id=selected_entity_id,
            is_owner=bool(entity_permissions.get("can_manage_tenant_structure")),
            can_manage_links=bool(current_user_is_entity_admin) and not bool(entity_permissions.get("support_read_only")),
        )
    )
    # A render fecha ligações vencidas (escrita): termina a transação para não ficar com lock aberto.
    session.commit()
    support_context_v1["support_link_entity_name"] = (
        request.session.get("entity_name", "") if request.session.get("support_link_entity_id") is not None else ""
    )
    # Pendencias dos processos (bloco no Home e contador no sino).
    home_blocks = build_home_blocks_v1(
        session,
        entity_id=selected_entity_id,
        user_id=current_user["id"],
        sidebar_menu_settings=list(page_data.get("sidebar_menu_settings", [])),
        visible_menu_keys=visible_menu_keys,
        history_map=dict(page_data.get("menu_process_history_map") or {}),
    )
    pending_blocks = home_blocks["pending_blocks"]
    # Card de suporte no Home, para quem tem o menu (nome e icone seguem a configuracao).
    support_home_menu = None
    if "servicos_e_suporte" in visible_menu_keys:
        support_row = next(
            (row for row in page_data.get("sidebar_menu_settings", []) if row.get("key") == "servicos_e_suporte"), {}
        )
        support_home_menu = {
            "label": support_row.get("label") or "Serviços e suporte",
            "icon_key": (support_row.get("menu_config") or {}).get("sidebar_icon") or "",
        }
    # Resumo geral do sistema so no Owner; nas outras entidades, quem tem a aba Utilizador ve os convites por aceitar.
    sees_admin = "administrativo" in visible_menu_keys
    is_owner_home = bool(entity_permissions.get("can_manage_tenant_structure"))
    home_pending_invites = None
    if sees_admin and not is_owner_home and (
        admin_tabs_by_profile is None or "utilizador" in admin_tabs_by_profile
    ):
        home_pending_invites = page_data.get("pending_users", [])
    context = {
        "request": request,
        "home_pending_invites": home_pending_invites,
        "support_home_menu": support_home_menu,
        "pending_blocks": pending_blocks,
        "leader_home": home_blocks["leader_home"],
        "home_pending_blocks": home_blocks["home_pending_blocks"],
        "leader_block_settings": normalize_leader_blocks_v1((settings_edit_data or {}).get("menu_config")),
        "show_system_summary": sees_admin and is_owner_home,
        "pending_total": sum(len(block["rows"]) for block in pending_blocks),
        "initial_menu_tabs": initial_menu_tabs,
        "active_tab_index": active_tab_index,
        "initial_menu_label": active_menu_label,
        "initial_menu_is_list_process": active_menu_is_list_process,
        "errors": [error] if error else [],
        "success": success or "",
        "generated_invite_link": (invite_link or "").strip(),
        "form_data": get_form_defaults(),
        "entity_form_data": get_entity_form_defaults(),
        "entity_edit_data": entity_edit_data,
        "entity_module_toggles": entity_module_toggles,
        "entity_module_toggles_editable": pode_gerir_modulos_v1(
            session,
            selected_entity_id,
            bool(entity_permissions.get("can_manage_tenant_structure")),
        ),
        "user_edit_data": user_edit_data,
        "user_function_options": user_function_options,
        "user_function_selected": user_function_selected,
        "user_function_base": user_function_base,
        "entity_readonly_mode": bool(entity_readonly_mode),
        "user_readonly_mode": bool(user_readonly_mode),
        "current_user": current_user,
        "current_user_is_admin": current_user_is_entity_admin,
        "adam_can_administer": adam_can_administer,
        "current_user_is_owner_admin": current_user_is_admin,
        "current_entity_number": selected_entity_number or "",
        "user_personal_data": user_personal_data,
        "entity_success": entity_success or "",
        "entity_error": entity_error or "",
        "next_entity_number": str(next_entity_number),
        "profile_success": profile_success or "",
        "profile_error": profile_error or "",
        "settings_success": settings_success or "",
        "settings_error": settings_error or "",
        "settings_edit_data": settings_edit_data,
        "settings_list_action_tabs": (
            list_action_tabs_v1(settings_edit_data)
            if settings_edit_data and settings_edit_data.get("is_list_process")
            else []
        ),
        "settings_list_actions": LIST_ACTIONS,
        "settings_mobile_app": mobile_settings_editor_v1(settings_edit_data, selected_entity_id),
        "process_list_source_menus": process_list_source_menus_v1,
        "process_list_source_subprocess_map": process_list_source_subprocess_map_v1,
        "selected_entity_number": str(selected_entity_number) if selected_entity_number is not None else "",
        "settings_edit_key": clean_settings_edit_key,
        "settings_action": clean_settings_action,
        "settings_tab": clean_settings_tab,
        "settings_edit_request_origin_menu": settings_edit_request_origin_menu_v1,
        "profile_tab": resolved_profile_tab,
        "initial_menu": resolved_menu,
        "initial_menu_target": initial_menu_target,
        "initial_dynamic_process_section": initial_dynamic_process_section,
        "initial_profile_section": clean_profile_section_from_query,
        "requested_profile_section": clean_profile_section_from_query,
        "requested_dynamic_process_section": clean_dynamic_section_from_query,
        "appgenesis_after_save": is_post_save_return,
        "sidebar_section_edit_key": str(sidebar_section_edit_key or "").strip().lower(),
        "auth_profile_edit_key": str(auth_profile_edit_key or "").strip().lower(),
        "sidebar_section_edit_data": sidebar_section_edit_data_v22,
        "active_sidebar_sections": active_sidebar_sections_v22,
        "inactive_sidebar_sections": inactive_sidebar_sections_v22,
        "admin_tab": (
            "utilizador"
            if resolved_admin_tab == "entidade" and not page_data.get("current_user_can_manage_tenant_structure")
            else resolved_admin_tab
        ),
        "admin_subprocess_state": admin_subprocess_state_v2,
        "auth_profile_subprocess_state": auth_profile_subprocess_state_v1,
        "funcoes_subprocess_state": funcoes_subprocess_state_v1,
        "departamentos_subprocess_state": departamentos_subprocess_state_v1,
        "admin_subprocess_menu_state": admin_subprocess_menu_state_v1,
        "admin_subprocess_entity_state": admin_subprocess_entity_state,
        "admin_subprocess_user_state": admin_subprocess_user_state,
        "admin_subprocess_system_admin_state": admin_subprocess_system_admin_state,
        "current_user_can_manage_tenant_structure": bool(entity_permissions.get("can_manage_tenant_structure", entity_permissions.get("can_manage_all_entities", False))),
        # Perfil no sistema: opcoes da lista (Utilizador: User; Owner e Super User so para quem gere a estrutura).
        "system_profile_options": [
            option
            for option in load_system_profile_options_v1(session)
            if option[0] == "default"
            or (
                option[0] in {"owner", "super_user"}
                and bool(entity_permissions.get("can_manage_tenant_structure", entity_permissions.get("can_manage_all_entities", False)))
            )
        ],
        # Administradores do sistema: so Legado e Owner (separador de administradores).
        "system_admin_profile_options": [
            option
            for option in load_system_profile_options_v1(session)
            if option[0] in {"legado", "owner"}
        ],
        "system_profile_labels": dict(load_system_profile_options_v1(session)),
        # Aba Sessao do editor de processo: pela funcao (acao editar no menu sessoes), nao so Owner.
        "current_user_can_edit_sessoes": bool(
            current_user_is_admin
            or can_act_on_menu_v1(
                session,
                user_id=current_user["id"],
                entity_id=get_session_entity_id(request),
                menu_key=MENU_SESSOES_KEY_V1,
                action="editar",
            )
        ),
        "current_user_can_manage_all_entities": bool(entity_permissions.get("can_manage_all_entities", False)),
        "menu_missing_actions": menu_missing_actions_v1,
        "menu_missing_actions_by_menu": menu_missing_actions_by_menu_v1,
        # Transportes de configuracao (separador Administrativo > Transportes e barra Request atual).
        "transport_state": build_transport_state(
            session,
            user=current_user,
            entity_id=get_session_entity_id(request),
            can_edit=bool(
                current_user_is_admin
                or can_use_transports_v1(session, current_user, get_session_entity_id(request))
            ),
            can_release=bool(current_user_is_entity_admin),
        ),
        "transport_open_request_id": str(transport_request_id or "").strip(),
        "transport_open_import_id": str(transport_import_id or "").strip(),
        "transport_imports": (
            list_imports(session, entity_id=get_session_entity_id(request))
            if transport_enabled() and current_user_is_entity_admin
            else []
        ),
        **page_data,
        **support_context_v1,
        "support_success": support_success,
        "support_error": support_error,
    }

    if "sessoes" in visible_menu_keys and context["current_user_can_edit_sessoes"]:
        from appgenesis.services.message_form import message_fields, preview_message

        entity_id = get_session_entity_id(request)
        if entity_id and can_act_on_menu_v1(
            session, user_id=current_user["id"], entity_id=entity_id, menu_key="sessoes", action="editar"
        ):
            settings_for_messages = public_whatsapp_settings(session, int(entity_id))
            from appgenesis.services.message_transport import WHATSAPP_WEB, transport_key

            context["messages_method"] = transport_key(settings_for_messages.get("additional_values", {}))
            web_method = context["messages_method"] == WHATSAPP_WEB
            context["messages_limit"] = 4096 if web_method else 1024
            context["messages_settings"] = settings_for_messages
            context["messages_fields"] = message_fields(
                sidebar_menu_settings, entity_id, settings_for_messages,
                _active_department_options_v1(session, entity_id), session=session, user_id=current_user["id"],
            )
            context["messages_tab"] = next((
                tab for tab in resolve_process_tabs_v1("sessoes", sidebar_menu_settings)
                if tab.key == "mensagens"
            ), None)
            context["messages_can_preview"] = can_act_on_menu_v1(
                session, user_id=current_user["id"], entity_id=entity_id, menu_key="agenda", action="exibir"
            )
            if resolved_menu == "sessoes" and context["messages_can_preview"] and request.query_params.get("preview") == "1":
                context["messages_preview"] = preview_message(session, int(entity_id), settings_for_messages)

    return templates.TemplateResponse(request, "new_user.html", context)

# Reexportado: importado deste modulo por outros ficheiros.
__all__ = [
    "delete_sidebar_menu_setting",
    "new_user_page",
]
