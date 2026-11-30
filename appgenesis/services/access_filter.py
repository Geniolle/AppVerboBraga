"""Filtro de acesso por funcao administrativa (menus).

Cadeia: perfil no sistema do utilizador -> funcoes ativas com esse perfil ->
perfis de autorizacao dessas funcoes -> menus (menu de origem) desses perfis.

Uma funcao com o marcador ALL_MENUS_FUNCTION_FLAG ("all_menus") da todos os menus da entidade,
com todas as acoes (ex.: funcao "Administrador (Owner)"), sem depender de perfis por menu.

Ativo apenas com APPGENESIS_ACCESS_FILTER_V1=1. Quando inativo, ou para o
utilizador owner, nao ha filtro (devolve None). Sem funcao/perfil, nao ha menus
(nem Home). Os menus nao dependem de requires_admin quando o filtro esta ativo.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import select

from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_CONFIG, FUNCTIONS_ADMIN_CONFIG
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
    AuthorizationProfileAdminRepository,
)
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    ALL_PROFILES_VALUE,
    FunctionsAdminRepository,
)
from appgenesis.models import Entity
from appgenesis.services.access_actions import ALL_ACTIONS, normalize_actions
from appgenesis.services.profile import parse_all_menus_origin_v1

ACCESS_FILTER_ENV_VAR = "APPGENESIS_ACCESS_FILTER_V1"
OWNER_SYSTEM_TYPE = "owner"
ALL_MENUS_FUNCTION_FLAG = "all_menus"


def _menu_section_by_key_v1(session: Any, entity_id: int | None) -> dict[str, str]:
    """Sessao de cada menu da entidade (para perfis 'Todos os menus' de uma sessao)."""
    from appgenesis.menu_settings import get_sidebar_menu_settings

    return {
        str(row.get("key") or "").strip().lower(): str(row.get("sidebar_section_key") or "").strip().lower()
        for row in get_sidebar_menu_settings(session, entity_id)
    }


def functions_for_user_v1(
    functions: list[dict[str, Any]],
    *,
    user_id: int | None,
    user_system_type: str,
) -> list[dict[str, Any]]:
    """Funcoes ativas que se aplicam ao utilizador.

    So valem as funcoes atribuidas ao utilizador na ficha (Administrativo > Utilizador >
    Funcoes administrativas) e as funcoes automaticas (base, ex.: Dados Basicos), que valem
    sempre. O Perfil no sistema ja nao atribui funcoes (user_system_type mantem-se na assinatura).
    """
    active = [row for row in functions if row.get("status") == "ativo"]
    base = [row for row in active if row.get("base")]
    if user_id is None:
        return base
    assigned = [row for row in active if not row.get("base") and int(user_id) in (row.get("user_ids") or [])]
    return base + assigned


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
    for function_row in functions_for_user_v1(functions, user_id=user_id, user_system_type=user_system_type):
        if function_row.get(ALL_MENUS_FUNCTION_FLAG):
            all_menus = True
        for key in function_row.get("authorization_profiles") or []:
            if key == ALL_PROFILES_VALUE:
                all_profiles = True
            else:
                profile_keys.add(str(key).strip().lower())
    return all_menus, all_profiles, profile_keys


def access_filter_enabled() -> bool:
    return os.getenv(ACCESS_FILTER_ENV_VAR, "0").strip().lower() in {"1", "true", "yes", "on"}


def resolve_allowed_menu_keys_v1(
    session: Any,
    *,
    entity_id: int | None,
    user_system_type: str | None,
    user_id: int | None = None,
) -> set[str] | None:
    """Menus permitidos ao utilizador, ou None quando nao ha filtro."""
    if not access_filter_enabled():
        return None
    clean_system_type = str(user_system_type or "").strip().lower()
    if clean_system_type == OWNER_SYSTEM_TYPE:
        return None
    if entity_id is None:
        return set()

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


def resolve_menu_actions_v1(
    session: Any,
    *,
    entity_id: int | None,
    user_system_type: str | None,
    menu_key: str,
    user_id: int | None = None,
) -> frozenset[str]:
    """Acoes permitidas no menu (exibir, editar, criar, eliminar).

    Sem filtro (flag desligada ou owner) devolve todas as acoes.
    Varios perfis do mesmo menu somam as acoes (uniao).
    """
    if not access_filter_enabled():
        return frozenset(ALL_ACTIONS)
    clean_system_type = str(user_system_type or "").strip().lower()
    if clean_system_type == OWNER_SYSTEM_TYPE:
        return frozenset(ALL_ACTIONS)
    if entity_id is None:
        return frozenset()

    all_menus, all_profiles, profile_keys = _user_functions_v1(
        session, entity_id=entity_id, user_id=user_id, user_system_type=clean_system_type
    )
    if all_menus:
        return frozenset(ALL_ACTIONS)
    if not all_profiles and not profile_keys:
        return frozenset()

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
    clean_menu_key = str(menu_key or "").strip().lower()
    menu_section: str | None = None
    actions: set[str] = set()
    for profile_row in profile_rows:
        if profile_row.get("status") != "ativo":
            continue
        if not all_profiles and str(profile_row.get("key") or "").lower() not in profile_keys:
            continue
        menu_origin = str(profile_row.get("menu_origin") or "").strip().lower()
        all_menus_section = parse_all_menus_origin_v1(menu_origin)
        if all_menus_section:
            if menu_section is None:
                menu_section = _menu_section_by_key_v1(session, entity_id).get(clean_menu_key, "")
            if all_menus_section != menu_section:
                continue
        elif menu_origin != clean_menu_key:
            continue
        actions.update(normalize_actions(profile_row.get("authorization_level")))
    return frozenset(actions)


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
    "resolve_menu_actions_v1",
    "apply_access_filter_to_menu_keys_v1",
    "resolve_allowed_menu_keys_v1",
]
