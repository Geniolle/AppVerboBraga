"""Filtro de acesso por funcao administrativa (menus e acoes). Sempre ligado, para todos.

Cadeia: funcoes atribuidas ao utilizador na ficha, por vinculo ou de base ->
perfis de autorizacao dessas funcoes -> menus (menu de origem) e acoes desses perfis.

Nao ha variavel de ambiente nem excecao (incluindo o Owner) que desligue o filtro. Quem precisa
de ver tudo recebe uma funcao que da tudo: ALL_MENUS_FUNCTION_FLAG ("all_menus"), ex.: a funcao
"Administrador (Owner)", que da todos os menus e acoes so dentro da sua propria entidade.
Sem funcao/perfil, nao ha menus (nem Home).
"""

from __future__ import annotations

from appgenesis.services.request_cache import memo
from appgenesis.services.user_system_type import user_system_type_v1

from typing import Any

from sqlalchemy import select

from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_CONFIG, FUNCTIONS_ADMIN_CONFIG
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
    AuthorizationProfileAdminRepository,
)
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    ALL_PROFILES_VALUE,
    ALL_DEPARTMENTS_VALUE,
    ALL_ROLES_VALUE,
    active_role_values,
    FunctionsAdminRepository,
)
from appgenesis.models import Entity, User
from appgenesis.services.access_actions import ACTION_EXIBIR, ALL_ACTIONS, normalize_actions
from appgenesis.services.profile import parse_all_menus_origin_v1
from appgenesis.services.entity_module_toggles import module_active_v1

ALL_MENUS_FUNCTION_FLAG = "all_menus"


# Resumos memorizados no pedido: cada leitura de get_sidebar_menu_settings copia a configuracao inteira.
@memo("menu_section_by_key_v1")
def _menu_section_by_key_v1(session: Any, entity_id: int | None) -> dict[str, str]:
    """Sessao de cada menu da entidade (para perfis 'Todos os menus' de uma sessao)."""
    from appgenesis.menu_settings import get_sidebar_menu_settings

    return {
        str(row.get("key") or "").strip().lower(): str(row.get("sidebar_section_key") or "").strip().lower()
        for row in get_sidebar_menu_settings(session, entity_id)
    }


def _function_scope_matches_v1(row: dict[str, Any], membership_pairs: frozenset[tuple[str, str]]) -> bool:
    """Departamento e cargo vazios abrangem mais: sem nada = todos; so cargo = esse cargo em qualquer departamento;
    so departamento = todos os cargos desse departamento."""
    department = str(row.get("department_id") or "").strip()
    role = str(row.get("role_id") or "").strip()
    if not department and not role:
        return True
    return ((department or ALL_DEPARTMENTS_VALUE), (role or ALL_ROLES_VALUE)) in membership_pairs


def functions_for_user_v1(
    functions: list[dict[str, Any]],
    *,
    user_id: int | None,
    user_system_type: str,
    membership_pairs: frozenset[tuple[str, str]] = frozenset(),
) -> list[dict[str, Any]]:
    """União de funções base, manuais e por vínculo, sem persistir acessos derivados."""
    active = [row for row in functions if row.get("status") == "ativo"]
    base = [row for row in active if row.get("base")]
    if user_id is None:
        return base
    return base + [
        row for row in active if not row.get("base") and (
            int(user_id) in (row.get("user_ids") or [])
            or (not row.get("inherited") and not row.get("all_menus")
                and row.get("system_profile") == "default"
                and ALL_PROFILES_VALUE not in (row.get("authorization_profiles") or [])
                and _function_scope_matches_v1(row, membership_pairs))
        )
    ]


@memo("membership_pairs")
def _membership_pairs(session: Any, entity_id: int, user_id: int) -> frozenset[tuple[str, str]]:
    from appgenesis.models.department import Department
    from appgenesis.models.entity_scoped import EntityDepartmentMembership as Link, EntityMember
    from appgenesis.services.contactos_view import STATE_STORAGE_KEY

    rows = session.execute(
        select(Link.department_id, Link.role_name, EntityMember.profile_custom_fields)
        .select_from(Link)
        .join(Entity, Entity.id == Link.entity_id)
        .join(Department, (Department.entity_id == Link.entity_id) & (Department.id == Link.department_id))
        .join(EntityMember, (EntityMember.entity_id == Link.entity_id) & (EntityMember.id == Link.entity_member_id))
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .where(Link.entity_id == entity_id, User.id == user_id, User.account_status == "active",
               EntityMember.deleted_at.is_(None),
               Link.is_active.is_(True), Department.is_active.is_(True))
    ).all()
    if not rows:
        return frozenset()
    roles = active_role_values(session, entity_id)
    pairs = set()
    for department, role, fields in rows:
        if (fields or {}).get(STATE_STORAGE_KEY) == "inativo" or not role:
            continue
        matches = [key for key, names in roles.items() if role in names]
        if len(matches) == 1:
            for department_key in (str(department), ALL_DEPARTMENTS_VALUE):
                pairs.add((department_key, matches[0]))
                pairs.add((department_key, ALL_ROLES_VALUE))
    return frozenset(pairs)


def _functions_with_active_module_v1(
    session: Any, functions: list[dict[str, Any]], *, entity_id: int,
) -> list[dict[str, Any]]:
    """Primeiro passo do acesso: a funcao com Modulo inativo na entidade sai aqui, antes de ler os perfis."""
    active_by_module: dict[str, bool] = {}
    kept: list[dict[str, Any]] = []
    for row in functions:
        module_key = str(row.get("module_key") or "").strip().lower()
        if module_key:
            if module_key not in active_by_module:
                active_by_module[module_key] = module_active_v1(session, entity_id, module_key)
            if not active_by_module[module_key]:
                continue
        kept.append(row)
    return kept


def effective_functions_v1(
    session: Any, functions: list[dict[str, Any]], *, entity_id: int, user_id: int | None, user_system_type: str,
) -> list[dict[str, Any]]:
    functions = _functions_with_active_module_v1(session, functions, entity_id=entity_id)
    pairs = frozenset()
    if user_id and entity_id and any(
        row.get("status") == "ativo" and (row.get("department_id") or row.get("role_id")) for row in functions
    ):
        pairs = _membership_pairs(session, entity_id, user_id)
    return functions_for_user_v1(functions, user_id=user_id, user_system_type=user_system_type,
                                 membership_pairs=pairs)


def automatic_user_functions_v1(session: Any, entity_id: int, user_id: int) -> list[tuple[str, str, str]]:
    """Linhas informativas da ficha. As atribuições manuais mantêm o controlo editável."""
    functions = FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(
        session, context={"entity_id": entity_id}
    )
    return [
        (row["key"], row["label"], "Atribuída automaticamente" if row.get("base") else "Por departamento e cargo")
        for row in effective_functions_v1(
            session, functions, entity_id=entity_id, user_id=user_id, user_system_type=""
        )
        if row.get("base") or user_id not in (row.get("user_ids") or [])
    ]


def _support_read_only_entity_v1(session: Any, *, entity_id: int | None, user_id: int | None) -> bool:
    """Owner com ligacao de suporte ativa nesta entidade legado: ve todos os menus, so leitura."""
    if entity_id is None or user_id is None:
        return False
    from appgenesis.services.permissions import support_link_entity_ids_for_user

    return int(entity_id) in support_link_entity_ids_for_user(session, int(user_id))


def _user_functions_v1(
    session: Any,
    *,
    entity_id: int,
    user_id: int | None,
    user_system_type: str,
) -> tuple[bool, bool, set[str]]:
    """(todos os menus?, todos os perfis?, chaves de perfil) das funcoes do utilizador na entidade."""
    functions = FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(
        session, context={"entity_id": entity_id}
    )
    all_menus = False
    all_profiles = False
    profile_keys: set[str] = set()
    for function_row in effective_functions_v1(
        session, functions, entity_id=entity_id, user_id=user_id, user_system_type=user_system_type
    ):
        if function_row.get(ALL_MENUS_FUNCTION_FLAG):
            all_menus = True
        for key in function_row.get("authorization_profiles") or []:
            if key == ALL_PROFILES_VALUE:
                all_profiles = True
            else:
                profile_keys.add(str(key).strip().lower())
    return all_menus, all_profiles, profile_keys


@memo("sees_all_menus_v1")
def sees_all_menus_v1(session: Any, *, entity_id: int | None, user_id: int | None) -> bool:
    """True se alguma funcao do utilizador na entidade da acesso a todos os menus."""
    if entity_id is None or user_id is None:
        return False
    system_type = user_system_type_v1(session, user_id)
    return _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=str(system_type or "").strip().lower()
    )[0]


def access_filter_enabled() -> bool:
    """O filtro esta sempre ligado (mantem-se so para os pontos de chamada existentes)."""
    return True


# Menus core (AGENTS 7): aparecem a qualquer utilizador da entidade, sem funcao. Todo o resto e por funcao.
CORE_MENU_KEYS_V1 = frozenset({"home", "meu_perfil", "agenda", "ausencias", "minhas_escalas"})


@memo("resolve_allowed_menu_keys_v1")
def resolve_allowed_menu_keys_v1(
    session: Any,
    *,
    entity_id: int | None,
    user_system_type: str | None,
    user_id: int | None = None,
) -> set[str]:
    """Menus permitidos ao utilizador (sempre um conjunto; sem entidade, nenhum). Inclui os menus core."""
    if entity_id is None:
        return set()
    return _function_menu_keys_v1(
        session, entity_id=entity_id, user_system_type=user_system_type, user_id=user_id
    ) | set(CORE_MENU_KEYS_V1)


def _function_menu_keys_v1(
    session: Any,
    *,
    entity_id: int,
    user_system_type: str | None,
    user_id: int | None,
) -> set[str]:
    """Menus dados pelas funcoes do utilizador (perfis com menu de origem)."""
    clean_system_type = str(user_system_type or "").strip().lower()
    if _support_read_only_entity_v1(session, entity_id=entity_id, user_id=user_id):
        return {key for key in _menu_section_by_key_v1(session, entity_id) if key}

    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=clean_system_type
    )
    if all_menus:
        return {key for key in _menu_section_by_key_v1(session, entity_id) if key}
    if not all_profiles and not profile_keys:
        return set()

    entity_number = session.execute(
        select(Entity.entity_number).where(Entity.id == entity_id).limit(1)
    ).scalar()

    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={
            "selected_entity_id": entity_id,
            "entity_number": "" if entity_number is None else str(entity_number),
        },
    )
    allowed: set[str] = set()
    section_by_menu: dict[str, str] | None = None
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        if all_menus_section:
            if section_by_menu is None:
                section_by_menu = _menu_section_by_key_v1(session, entity_id)
            allowed.update(key for key, section in section_by_menu.items() if section == all_menus_section)
        elif menu_origin:
            allowed.add(menu_origin)
    return allowed


@memo("resolve_menu_actions_map_v1")
def resolve_menu_actions_map_v1(
    session: Any,
    *,
    entity_id: int | None,
    user_system_type: str | None,
    menu_keys: Any,
    user_id: int | None = None,
) -> dict[str, frozenset[str]]:
    """Acoes permitidas (exibir, editar, criar, eliminar) em cada menu de menu_keys.

    Varios perfis do mesmo menu somam as acoes (uniao). Sem entidade, nenhuma acao.
    Le funcoes e perfis uma vez para todos os menus.
    """
    clean_keys = [str(key or "").strip().lower() for key in (menu_keys or []) if str(key or "").strip()]
    empty = {key: frozenset() for key in clean_keys}
    clean_system_type = str(user_system_type or "").strip().lower()
    if entity_id is None:
        return empty
    if _support_read_only_entity_v1(session, entity_id=entity_id, user_id=user_id):
        return {key: frozenset({ACTION_EXIBIR}) for key in clean_keys}

    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=clean_system_type
    )
    if all_menus:
        return {key: frozenset(ALL_ACTIONS) for key in clean_keys}
    if not all_profiles and not profile_keys:
        return empty

    entity_number = session.execute(
        select(Entity.entity_number).where(Entity.id == entity_id).limit(1)
    ).scalar()

    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={
            "selected_entity_id": entity_id,
            "entity_number": "" if entity_number is None else str(entity_number),
        },
    )
    sections: dict[str, str] | None = None
    actions: dict[str, set[str]] = {key: set() for key in clean_keys}
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        profile_actions = normalize_actions(profile_row.get("authorization_level"))
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        for key in clean_keys:
            if all_menus_section:
                if sections is None:
                    sections = _menu_section_by_key_v1(session, entity_id)
                if all_menus_section != sections.get(key, ""):
                    continue
            elif menu_origin != key:
                continue
            actions[key].update(profile_actions)
    return {key: frozenset(value) for key, value in actions.items()}


# Menu que governa as Definicoes (Sessoes, Menu, Departamentos) e a sua edicao.
MENU_SESSOES_KEY_V1 = "sessoes"


# Condicao do perfil: so os registos dos departamentos em que o utilizador tem a funcao.
DEPARTMENT_CONDITION_V1 = "departamento_funcao"
DEPARTMENT_RECORD_SCOPE_V1 = "departamento"


def _record_conditions_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str
) -> dict[str, set[str]]:
    """Condicao -> perfis do utilizador que a dao neste menu (so perfis ativos com exibir)."""
    if entity_id is None or user_id is None:
        return {}
    system_type = user_system_type_v1(session, user_id)
    clean_system_type = str(system_type or "").strip().lower()
    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=clean_system_type
    )
    clean_menu_key = str(menu_key or "").strip().lower()
    if all_menus:
        return {"todos_registos": set()}
    if not all_profiles and not profile_keys:
        return {}
    entity_number = session.execute(select(Entity.entity_number).where(Entity.id == entity_id).limit(1)).scalar()
    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={"selected_entity_id": entity_id, "entity_number": "" if entity_number is None else str(entity_number)},
    )
    sections: dict[str, str] | None = None
    conditions: dict[str, set[str]] = {}
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        if "exibir" not in normalize_actions(profile_row.get("authorization_level")):
            continue
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        if all_menus_section:
            if sections is None:
                sections = _menu_section_by_key_v1(session, entity_id)
            if all_menus_section != sections.get(clean_menu_key, ""):
                continue
        elif menu_origin != clean_menu_key:
            continue
        condition = str(profile_row.get("condicao") or "todos_registos").strip().lower()
        conditions.setdefault(condition, set()).add(str(profile_row.get("key") or "").strip().lower())
    return conditions


@memo("record_scope_for_menu_v1")
def record_scope_for_menu_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str
) -> str:
    """Quais os registos de um processo que o utilizador ve, pela Condicao dos perfis com exibir.

    "todos": algum perfil aplicavel tem Condicao "todos_registos" (ou sem Condicao, ou tudo).
    "departamento": algum perfil tem "departamento_funcao"; os registos saem de department_scope_v1.
    "proprio": so perfis "registo_utilizador" (so os registos criados pelo proprio utilizador).
    "": nenhum perfil aplicavel com exibir.
    """
    conditions = _record_conditions_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    if "todos_registos" in conditions:
        return "todos"
    if DEPARTMENT_CONDITION_V1 in conditions:
        return DEPARTMENT_RECORD_SCOPE_V1
    if conditions:
        return "proprio"
    return ""


def department_scope_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str
) -> tuple[frozenset[str], bool]:
    """(nomes dos departamentos, em minusculas; tambem ve os que criou?) para o ambito "departamento".

    Os departamentos saem da funcao que da o perfil cruzada com os vinculos ativos da pessoa:
    - Departamento + Cargo: so esse cargo nesse departamento.
    - So Cargo: esse cargo em qualquer departamento da pessoa.
    - So Departamento: todos os cargos desse departamento.
    - Sem nada (generica): todos os departamentos em que a pessoa tem vinculo ativo.
    Pessoa sem vinculo que case: nenhum departamento.
    """
    conditions = _record_conditions_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    profile_keys = conditions.get(DEPARTMENT_CONDITION_V1)
    if not profile_keys:
        return frozenset(), False
    own_too = "registo_utilizador" in conditions
    functions = FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(session, context={"entity_id": entity_id})
    pairs = _membership_pairs(session, int(entity_id), int(user_id))
    department_ids: set[int] = set()
    for row in effective_functions_v1(
        session, functions, entity_id=int(entity_id), user_id=int(user_id), user_system_type=""
    ):
        granted = {str(key).strip().lower() for key in row.get("authorization_profiles") or []}
        department, role = str(row.get("department_id") or ""), str(row.get("role_id") or "")
        if not granted & profile_keys:
            continue
        department_ids.update(
            int(pair_department) for pair_department, pair_role in pairs
            if pair_department != ALL_DEPARTMENTS_VALUE
            and (not role or pair_role == role)
            and (not department or department in {pair_department, ALL_DEPARTMENTS_VALUE})
        )
    if not department_ids:
        return frozenset(), own_too
    from appgenesis.models.department import Department

    names = session.scalars(
        select(Department.name).where(
            Department.entity_id == int(entity_id), Department.id.in_(department_ids), Department.is_active.is_(True)
        )
    ).all()
    return frozenset(str(name).strip().casefold() for name in names), own_too


# Opcao do perfil "Ocultar" que nao e uma aba: o cartao (e os registos) inativos da lista.
HIDDEN_INACTIVE_RECORDS_KEY_V1 = "__inativos"


TAB_WILDCARD_V1 = "*"


def hidden_by_default_deny_v1(menu_tabs: set[str] | frozenset[str], allowed_tabs: set[str] | frozenset[str]) -> set[str]:
    """Default deny: toda a aba do menu fica oculta, exceto as que um perfil aplicavel com exibir der.

    allowed_tabs contem TAB_WILDCARD_V1 quando um perfil da o menu inteiro ("todos").
    """
    if TAB_WILDCARD_V1 in allowed_tabs:
        return set()
    return {tab for tab in menu_tabs if tab not in allowed_tabs}


@memo("menu_tabs_by_key_v1")
def _menu_tabs_by_key_v1(session: Any, entity_id: int) -> dict[str, set[str]]:
    """Abas de cada menu (cabecalhos de campos, cabecalhos de configuracao e consultas), da configuracao da entidade."""
    from appgenesis.menu_settings import get_sidebar_menu_settings

    tabs_by_menu: dict[str, set[str]] = {}
    for row in get_sidebar_menu_settings(session, entity_id):
        tabs = tabs_by_menu.setdefault(str(row.get("key") or "").strip().lower(), set())
        for item in row.get("process_visible_field_rows") or []:
            if isinstance(item, dict) and str(item.get("header_key") or "").strip():
                tabs.add(str(item["header_key"]).strip().lower())
        config = row.get("menu_config") if isinstance(row.get("menu_config"), dict) else {}
        for field in config.get("additional_fields") or []:
            if isinstance(field, dict) and field.get("field_type") == "header" and str(field.get("key") or "").strip():
                tabs.add(str(field["key"]).strip().lower())
        for tab in config.get("query_tabs") or []:
            if isinstance(tab, dict) and str(tab.get("key") or "").strip():
                tabs.add(str(tab["key"]).strip().lower())
    return tabs_by_menu


def _menu_tab_keys_v1(session: Any, entity_id: int, menu_key: str) -> set[str]:
    return _menu_tabs_by_key_v1(session, entity_id).get(menu_key, set())


@memo("hidden_tab_keys_v1")
def hidden_tab_keys_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str
) -> frozenset[str]:
    """Abas do processo ocultas ao utilizador (default deny).

    Aba visivel so se um perfil aplicavel com exibir a der (funcao + perfil). O resto do menu fica oculto.
    Perfis aplicaveis com "Ocultar" acrescentam ocultos (ex.: __inativos), intersecao entre perfis.
    """
    if entity_id is None or user_id is None:
        return frozenset()
    system_type = user_system_type_v1(session, user_id)
    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=str(system_type or "").strip().lower()
    )
    if all_menus:
        return frozenset()
    clean_menu_key = str(menu_key or "").strip().lower()
    # Menu core: as abas nao sao negadas por defeito (o Ocultar do perfil continua a valer).
    menu_tabs = set() if clean_menu_key in CORE_MENU_KEYS_V1 else _menu_tab_keys_v1(session, entity_id, clean_menu_key)
    if not all_profiles and not profile_keys:
        return frozenset(menu_tabs)
    entity_number = session.execute(select(Entity.entity_number).where(Entity.id == entity_id).limit(1)).scalar()
    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={"selected_entity_id": entity_id, "entity_number": "" if entity_number is None else str(entity_number)},
    )
    sections: dict[str, str] | None = None
    allowed: set[str] = set()
    hidden: set[str] | None = None
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        if "exibir" not in normalize_actions(profile_row.get("authorization_level")):
            continue
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        if all_menus_section:
            if sections is None:
                sections = _menu_section_by_key_v1(session, entity_id)
            if all_menus_section != sections.get(clean_menu_key, ""):
                continue
        elif menu_origin != clean_menu_key:
            continue
        tab = str(profile_row.get("tab_origin") or "").strip().lower().partition(":")[2]
        allowed.add(TAB_WILDCARD_V1 if not tab or tab == "todos" else tab)
        tokens = str(profile_row.get("abas_ocultas") or "").lower().split(",")
        profile_hidden = {
            tab_key for menu, _, tab_key in (token.strip().partition(".") for token in tokens)
            if menu == clean_menu_key and tab_key
        }
        hidden = profile_hidden if hidden is None else hidden & profile_hidden
    hidden_set = set(hidden_by_default_deny_v1(menu_tabs, allowed))
    hidden_set |= hidden or set()
    return frozenset(hidden_set)


@memo("administrativo_allowed_tabs_v1")
def administrativo_allowed_tabs_v1(session: Any, *, entity_id: int | None, user_id: int | None) -> frozenset[str] | None:
    """Abas do Administrativo que o utilizador pode ver pelos perfis aplicaveis com Exibir.

    Perfil com Cabecalho (aba) concreto mostra so essa aba (ex.: Adam). Perfil "Todos os cabecalhos",
    perfil com todos os menus da secao ou funcao com todos os menus: None = sem restricao. Sem perfil aplicavel: vazio (default deny).
    """
    if entity_id is None or user_id is None:
        return None
    system_type = user_system_type_v1(session, user_id)
    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=str(system_type or "").strip().lower()
    )
    if all_menus:
        return None
    if not all_profiles and not profile_keys:
        return frozenset()
    entity_number = session.execute(select(Entity.entity_number).where(Entity.id == entity_id).limit(1)).scalar()
    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={"selected_entity_id": entity_id, "entity_number": "" if entity_number is None else str(entity_number)},
    )
    allowed: set[str] = set()
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        if ACTION_EXIBIR not in normalize_actions(profile_row.get("authorization_level")):
            continue
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        if all_menus_section:
            # Perfil "todos os menus" da secao do Administrativo (ex.: funcao do Owner): abre todas as abas.
            if _menu_section_by_key_v1(session, entity_id).get("administrativo") == all_menus_section:
                return None
            continue
        if menu_origin != "administrativo":
            continue
        tab = str(profile_row.get("tab_origin") or "").strip().lower().partition(":")[2]
        allowed.add(TAB_WILDCARD_V1 if not tab or tab == "todos" else tab)
    if TAB_WILDCARD_V1 in allowed:
        return None
    return frozenset(allowed)


def hide_process_tabs_v1(setting: dict[str, Any], hidden: frozenset[str]) -> None:
    """Retira do processo as abas ocultas; a lista completa fica em _objeto_full (telas administrativas)."""
    if not hidden:
        return
    if HIDDEN_INACTIVE_RECORDS_KEY_V1 in hidden:
        setting["hide_inactive_records"] = True
    full = setting.setdefault("_objeto_full", {})
    rows = list(setting.get("process_visible_field_rows") or [])
    full.setdefault("process_visible_field_rows", rows)
    setting["process_visible_field_rows"] = [
        row for row in rows if str(row.get("header_key") or "").strip().lower() not in hidden
    ]
    menu_config = setting.get("menu_config")
    if isinstance(menu_config, dict) and menu_config.get("query_tabs"):
        full.setdefault("menu_config", menu_config)
        setting["menu_config"] = {
            **menu_config,
            "query_tabs": [tab for tab in menu_config["query_tabs"] if str(tab.get("key") or "") not in hidden],
        }


def allowed_object_fields_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str
) -> set[str] | None:
    """Campos que o utilizador pode ver no processo (Objeto de autorizacao dos perfis com exibir).

    None: sem restricao (algum perfil aplicavel nao tem Objeto, ou nao ha perfis).
    set: uniao dos campos marcados nos perfis aplicaveis.
    """
    levels = object_field_levels_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    return None if levels is None else set(levels)


@memo("object_field_modes_v1")
def object_field_modes_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str, tab: str | None = None
) -> dict[str, frozenset[str]] | None:
    """Campo -> modos dados pelos perfis aplicaveis: "edit" (alterar) ou "view" (so visualizar).

    O Objeto define acesso ao campo. O escopo por registo e definido pela Condicao do perfil.
    Token "menu.campo": alterar. "menu.campo:v": so visualizar.
    None: sem restricao (ver todos os campos, alterar todos).
    """
    if entity_id is None or user_id is None:
        return None
    system_type = user_system_type_v1(session, user_id)
    clean_system_type = str(system_type or "").strip().lower()
    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=clean_system_type
    )
    clean_menu_key = str(menu_key or "").strip().lower()
    # Menu core sem nenhuma funcao: sem restricao (dados proprios). Com funcao, so o Objeto dos perfis libera campos.
    if all_menus or (clean_menu_key in CORE_MENU_KEYS_V1 and not all_profiles and not profile_keys):
        return None
    if not all_profiles and not profile_keys:
        return {}
    entity_number = session.execute(select(Entity.entity_number).where(Entity.id == entity_id).limit(1)).scalar()
    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={"selected_entity_id": entity_id, "entity_number": "" if entity_number is None else str(entity_number)},
    )
    sections: dict[str, str] | None = None
    modes: dict[str, set[str]] = {}
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        profile_actions = normalize_actions(profile_row.get("authorization_level"))
        if "exibir" not in profile_actions:
            continue
        profile_can_edit = "editar" in profile_actions
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        if all_menus_section:
            if sections is None:
                sections = _menu_section_by_key_v1(session, entity_id)
            if all_menus_section != sections.get(clean_menu_key, ""):
                continue
        elif menu_origin != clean_menu_key:
            continue
        objeto = str(profile_row.get("objeto") or "").strip()
        if not objeto:
            # Perfil sem Objeto: nao restringe campos (comportamento existente e perfis de lider em producao).
            return None
        for target_field, mode in objeto_field_modes_from_text_v1(
            objeto, clean_menu_key=clean_menu_key, menu_origin=menu_origin,
            can_edit=profile_can_edit, tab=tab,
        ):
            modes.setdefault(target_field, set()).add(mode)
    # Default deny: sem perfil aplicavel nao ha campos. Com Objeto, so os campos marcados ficam visiveis.
    return {field: frozenset(field_modes) for field, field_modes in modes.items()}


def objeto_tokens_v1(
    objeto: str, *, clean_menu_key: str, menu_origin: str, can_edit: bool
) -> list[tuple[str, str, str]]:
    """Tokens do Objeto de um perfil -> [(campo, "edit"|"view", aba)]; aba "*" = todas as abas.

    Token "processo.campo" (ou "campo" antigo), sufixo ":v" = so visualizar,
    sufixo "@aba" = so nessa aba ("@todos" e token sem "@" = todas).
    """
    result: list[tuple[str, str, str]] = []
    for part in str(objeto or "").split(","):
        part = part.strip().lower()
        if not part:
            continue
        view_only = part.endswith(":v")
        if view_only:
            part = part[:-2]
        part, _, token_tab = part.partition("@")
        scope = "*" if not token_tab or token_tab == "todos" else token_tab
        process_part, dot, field_part = part.partition(".")
        if dot:
            if process_part != clean_menu_key:
                continue
            target_field = field_part
        elif menu_origin == clean_menu_key:
            target_field = part
        else:
            continue
        result.append((target_field, "edit" if can_edit and not view_only else "view", scope))
    return result


def objeto_field_modes_from_text_v1(
    objeto: str, *, clean_menu_key: str, menu_origin: str, can_edit: bool, tab: str | None
) -> list[tuple[str, str]]:
    """Campo -> modo ("edit"|"view") para a aba pedida.

    tab "*": todas as abas (usado para o que o menu mostra). tab None: so tokens sem aba (fail closed).
    """
    result: list[tuple[str, str]] = []
    for field, mode, scope in objeto_tokens_v1(
        objeto, clean_menu_key=clean_menu_key, menu_origin=menu_origin, can_edit=can_edit
    ):
        if tab == "*" or scope == "*" or (tab is not None and scope == tab):
            result.append((field, mode))
    return result


@memo("granted_object_fields_v1")
def granted_object_fields_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str
) -> set[str]:
    """Campos escritos no Objeto de um perfil aplicavel com exibir.

    Ao contrario de allowed_object_fields_v1, "sem restricao" nao conta (nem para quem ve todos os menus):
    serve campos que so se veem quando atribuidos.
    """
    if entity_id is None or user_id is None:
        return set()
    system_type = user_system_type_v1(session, user_id)
    _, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=str(system_type or "").strip().lower()
    )
    clean_menu_key = str(menu_key or "").strip().lower()
    entity_number = session.execute(select(Entity.entity_number).where(Entity.id == entity_id).limit(1)).scalar()
    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={"selected_entity_id": entity_id, "entity_number": "" if entity_number is None else str(entity_number)},
    )
    granted: set[str] = set()
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        if "exibir" not in normalize_actions(profile_row.get("authorization_level")):
            continue
        for part in str(profile_row.get("objeto") or "").lower().split(","):
            part = part.strip()
            if part.endswith(":v"):
                part = part[:-2]
            part = part.partition("@")[0]
            process_part, dot, field_part = part.partition(".")
            if dot and process_part == clean_menu_key:
                granted.add(field_part)
    return granted


def object_field_levels_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str, tab: str | None = None
) -> dict[str, bool] | None:
    """Campo -> pode alterar (True) ou so visualizar (False), a partir do Objeto dos perfis aplicaveis.

    Um campo so pode alterar se algum perfil aplicavel der Editar (ou Editar fora do proprio registo).
    Campo fora do Objeto fica oculto. None: sem restricao.
    """
    modes = object_field_modes_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, tab=tab)
    if modes is None:
        return None
    return {field: "edit" in field_modes for field, field_modes in modes.items()}


@memo("object_field_scopes_v1")
def object_field_scopes_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str
) -> dict[str, frozenset[str]] | None:
    """Campo -> abas onde o Objeto dos perfis aplicaveis o concede ("*" = todas). None: sem restricao.

    Mesma selecao de perfis que object_field_modes_v1; usado pelo browser para esconder campos fora da aba.
    """
    if entity_id is None or user_id is None:
        return None
    system_type = user_system_type_v1(session, user_id)
    clean_system_type = str(system_type or "").strip().lower()
    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=clean_system_type
    )
    clean_menu_key = str(menu_key or "").strip().lower()
    # Menu core sem nenhuma funcao: sem restricao (dados proprios). Com funcao, so o Objeto dos perfis libera campos.
    if all_menus or (clean_menu_key in CORE_MENU_KEYS_V1 and not all_profiles and not profile_keys):
        return None
    if not all_profiles and not profile_keys:
        return {}
    entity_number = session.execute(select(Entity.entity_number).where(Entity.id == entity_id).limit(1)).scalar()
    profile_rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session,
        context={"selected_entity_id": entity_id, "entity_number": "" if entity_number is None else str(entity_number)},
    )
    sections: dict[str, str] | None = None
    scopes: dict[str, set[str]] = {}
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        profile_actions = normalize_actions(profile_row.get("authorization_level"))
        if "exibir" not in profile_actions:
            continue
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        if all_menus_section:
            if sections is None:
                sections = _menu_section_by_key_v1(session, entity_id)
            if all_menus_section != sections.get(clean_menu_key, ""):
                continue
        elif menu_origin != clean_menu_key:
            continue
        objeto = str(profile_row.get("objeto") or "").strip()
        if not objeto:
            return None
        for field, _mode, scope in objeto_tokens_v1(
            objeto, clean_menu_key=clean_menu_key, menu_origin=menu_origin,
            can_edit="editar" in profile_actions,
        ):
            scopes.setdefault(field, set()).add(scope)
    return {field: frozenset(values) for field, values in scopes.items()}


@memo("can_act_on_menu_v1")
def can_act_on_menu_v1(session: Any, *, user_id: int | None, entity_id: int | None, menu_key: str, action: str) -> bool:
    """Permissao por funcao: True se alguma funcao atribuida da entidade da a acao no menu. Sem fixos por tipo."""
    if user_id is None:
        return False
    system_type = user_system_type_v1(session, user_id)
    return action in resolve_menu_actions_v1(
        session, entity_id=entity_id, user_system_type=system_type, menu_key=menu_key, user_id=user_id
    )


@memo("resolve_menu_actions_v1")
def resolve_menu_actions_v1(
    session: Any,
    *,
    entity_id: int | None,
    user_system_type: str | None,
    menu_key: str,
    user_id: int | None = None,
) -> frozenset[str]:
    """Acoes permitidas no menu (exibir, editar, criar, eliminar). Sem entidade, nenhuma acao."""
    clean_menu_key = str(menu_key or "").strip().lower()
    return resolve_menu_actions_map_v1(
        session,
        entity_id=entity_id,
        user_system_type=user_system_type,
        menu_keys=[clean_menu_key],
        user_id=user_id,
    ).get(clean_menu_key, frozenset())


def apply_access_filter_to_menu_keys_v1(
    visible_menu_keys: set[str],
    allowed_menu_keys: set[str] | None,
) -> set[str]:
    if allowed_menu_keys is None:
        return visible_menu_keys
    return {key for key in visible_menu_keys if key in allowed_menu_keys}


__all__ = [
    "ALL_MENUS_FUNCTION_FLAG",
    "access_filter_enabled",
    "resolve_menu_actions_map_v1",
    "resolve_menu_actions_v1",
    "can_act_on_menu_v1",
    "record_scope_for_menu_v1",
    "department_scope_v1",
    "DEPARTMENT_CONDITION_V1",
    "DEPARTMENT_RECORD_SCOPE_V1",
    "allowed_object_fields_v1",
    "object_field_levels_v1",
    "object_field_scopes_v1",
    "MENU_SESSOES_KEY_V1",
    "apply_access_filter_to_menu_keys_v1",
    "resolve_allowed_menu_keys_v1",
]
