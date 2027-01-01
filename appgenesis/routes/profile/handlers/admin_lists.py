from __future__ import annotations

from typing import Any
from fastapi import (
    Request,
    status,
)
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from appgenesis.services.transport_requests import track_config_transport_v1
from appgenesis.admin_subprocesses.multiply_fields import group_multiply_fields_v1, read_multiply_rows_v1
from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config
from appgenesis.admin_subprocesses.repositories.functions_repository import actor_manages_only_member_functions_v1
from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.services.auth_profile_entity_scope import (
    build_auth_profile_entity_context_v1,
    get_entity_profile_scope_v1,
    resolve_visibility_scope_for_entity_v1,
)
from appgenesis.services.entity_module_toggles import pode_gerir_modulos_v1
from appgenesis.services.page import resolve_visible_menu_keys_v1
from appgenesis.services.process_tabs import resolve_subprocess_section_fields_v1
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.session import (
    get_current_user,
    get_session_entity_id,
)
from appgenesis.routes.profile.router import router
from appgenesis.routes.profile.handlers.profile_common import (
    _sanitize_users_new_return_url_post_save_v6,
)


# ---------------------------------------------------------------------------
# Funções administrativas (Administrativo > Funções administrativas)
# ---------------------------------------------------------------------------

_FUNCTIONS_FALLBACK_URL = "/users/new?menu=administrativo&admin_tab=funcoes_administrativas&target=funcoes-administrativas-card#funcoes-administrativas-card"
_FUNCTIONS_ERROR_MESSAGES = {
    "department_required_for_all_roles": "Selecione um departamento para incluir todos os cargos.",
    "invalid_organization": "Escolha um departamento e um cargo ativos da entidade ou deixe os campos em branco.",
    "label_required": "Nome da função é obrigatório.",
    "not_found": "Função não encontrada.",
    "active_function": "Só é possível eliminar funções inativas.",
    "system_profile_required": "Escolha o perfil no sistema da função.",
    "system_profile_admin_not_allowed": "O Admin vê todos os menus e não usa funções. Escolha User, Super User ou Legado.",
    "profile_required": "Escolha pelo menos um perfil de autorização.",
    "invalid_module": "Módulo inválido.",
    "module_owner_only": "Só o Owner na entidade 1000 escolhe o Módulo.",
    "profile_duplicate": "Cada perfil de autorização só pode ser escolhido uma vez.",
    "profile_not_found": "Perfil de autorização inválido ou inativo.",
    "menu_not_found": "Menu Administrativo não configurado para esta entidade.",
    "profile_all_exclusive": "\"Todos os perfis\" não pode ser combinado com outros perfis.",
    "admin_profile_owner_only": "Só o owner gere funções de perfis de administrador.",
}


def _functions_redirect(return_url: str, extra: dict[str, Any]) -> RedirectResponse:
    safe_url = _sanitize_users_new_return_url_post_save_v6(return_url, extra)
    return RedirectResponse(url=safe_url or _FUNCTIONS_FALLBACK_URL, status_code=status.HTTP_303_SEE_OTHER)


def _functions_actor_allowed(request: Request, session: Session) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    current_user = get_current_user(request, session)
    if current_user is None:
        return None, {}
    selected_entity_id = get_session_entity_id(request)
    entity_permissions = get_user_entity_permissions(
        session,
        current_user["id"],
        current_user["login_email"],
        selected_entity_id,
    )
    visible_keys = resolve_visible_menu_keys_v1(
        session, current_user["id"], current_user["login_email"], selected_entity_id
    )
    if "administrativo" not in visible_keys:
        return None, {}
    entity_context = build_auth_profile_entity_context_v1(
        session,
        selected_entity_id=entity_permissions.get("selected_entity_id"),
        permissions=entity_permissions,
    )
    entity_context["member_profiles_only"] = actor_manages_only_member_functions_v1(entity_permissions)
    # Modulo da funcao: so o Owner na entidade 1000 (mesma regra do campo Modulo do perfil).
    entity_context["pode_gerir_modulos"] = pode_gerir_modulos_v1(
        session,
        selected_entity_id,
        bool(entity_permissions.get("can_manage_tenant_structure")),
    )
    return current_user, entity_context


@router.post("/users/functions/save")
async def save_authorization_function(request: Request) -> RedirectResponse:
    from appgenesis.admin_subprocesses.repositories.functions_repository import (
        FunctionsAdminRepository,
        list_active_profile_options,
    )

    submitted_form = await request.form()
    mode = str(submitted_form.get("functions_mode") or "create").strip().lower()
    edit_key = str(submitted_form.get("original_functions_key") or "").strip().lower() if mode == "edit" else ""
    return_url = str(submitted_form.get("functions_return_url") or "").strip()

    with SessionLocal() as session:
        current_user, entity_context = _functions_actor_allowed(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        config = get_admin_subprocess_config("funcoes_administrativas")
        repo = FunctionsAdminRepository(config)
        entity_number = entity_context.get("selected_entity_number", "")
        allowed_profile_keys = [
            key
            for key, _label in list_active_profile_options(
                session,
                get_admin_subprocess_config("perfil_de_autorizacao"),
                user_id=current_user["id"],
                entity_number=entity_number,
            )
        ]
        ok, reason, _saved_key = repo.save_row(
            session,
            {
                "label": str(submitted_form.get("functions_label") or "").strip(),
                **(
                    {"system_profile": str(submitted_form.get("functions_system_profile") or "").strip().lower()}
                    if "functions_system_profile" in submitted_form
                    else {}
                ),
                "visibility_scope_mode": resolve_visibility_scope_for_entity_v1(
                    submitted_form.get("functions_visibility_scope_mode"),
                    get_entity_profile_scope_v1(session, get_session_entity_id(request)),
                ),
                "status": str(submitted_form.get("functions_status") or "").strip(),
                "authorization_profiles": submitted_form.getlist("functions_authorization_profiles"),
                **{
                    key: submitted_form[f"functions_{key}"]
                    for key in ("department_id", "role_id")
                    if f"functions_{key}" in submitted_form
                },
                "hidden_field_rules": submitted_form.get("functions_hidden_field_rules") or "[]",
                **(
                    {"module_key": str(submitted_form.get("functions_module_key") or "")}
                    if "functions_module_key" in submitted_form
                    else {}
                ),
            },
            context={
                "entity_id": get_session_entity_id(request),
                "entity_number": entity_number,
                "allowed_profile_keys": allowed_profile_keys,
                "member_profiles_only": entity_context.get("member_profiles_only", True),
                "pode_gerir_modulos": entity_context.get("pode_gerir_modulos", False),
            },
            edit_key=edit_key,
        )
        if not ok:
            return _functions_redirect(
                return_url,
                {"profile_error": _FUNCTIONS_ERROR_MESSAGES.get(reason, "Não foi possível guardar a função.")},
            )
        session.commit()

    success = "Função atualizada com sucesso." if edit_key else "Função criada com sucesso."
    return _functions_redirect(return_url, {"profile_success": success})


@router.post("/users/functions/delete")
async def delete_authorization_function(request: Request) -> RedirectResponse:
    from appgenesis.admin_subprocesses.repositories.functions_repository import FunctionsAdminRepository

    submitted_form = await request.form()
    key = str(submitted_form.get("functions_key") or "").strip().lower()
    return_url = str(submitted_form.get("functions_return_url") or "").strip()

    with SessionLocal() as session:
        current_user, entity_context = _functions_actor_allowed(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        repo = FunctionsAdminRepository(get_admin_subprocess_config("funcoes_administrativas"))
        ok, reason = repo.delete_row(
            session,
            key,
            context={
                "entity_id": get_session_entity_id(request),
                "member_profiles_only": entity_context.get("member_profiles_only", True),
            },
        )
        if not ok:
            return _functions_redirect(
                return_url,
                {"profile_error": _FUNCTIONS_ERROR_MESSAGES.get(reason, "Não foi possível eliminar a função.")},
            )
        session.commit()

    return _functions_redirect(return_url, {"profile_success": "Função eliminada com sucesso."})


# ---------------------------------------------------------------------------
# Departamentos (Sistema > Definições > Departamentos)
# ---------------------------------------------------------------------------

_DEPARTMENTS_FALLBACK_URL = "/users/new?menu=sessoes&admin_tab=departamentos&target=departamentos-card#departamentos-card"
_DEPARTMENTS_ERROR_MESSAGES = {
    "label_required": "Nome do departamento é obrigatório.",
    "not_found": "Departamento não encontrado.",
    "duplicate_name": "Já existe um departamento com este nome.",
    "active_department": "Só é possível eliminar departamentos inativos.",
    "in_use": "Departamento em uso por membros; não pode ser eliminado.",
    "in_supplies": "Departamento com saídas registadas em Mercadorias; não pode ser eliminado.",
    "menu_not_found": "Entidade ativa não identificada.",
}


def _departments_delete_message_v1(reason: str) -> str:
    """Mensagem de erro ao eliminar departamento; a função ligada aparece pelo nome (D11)."""
    if reason.startswith("in_function:"):
        return f"O departamento está associado à função {reason.split(':', 1)[1]}."
    return _DEPARTMENTS_ERROR_MESSAGES.get(reason, "Não foi possível eliminar o departamento.")


def _departments_redirect(return_url: str, extra: dict[str, Any]) -> RedirectResponse:
    safe_url = _sanitize_users_new_return_url_post_save_v6(return_url, extra)
    return RedirectResponse(url=safe_url or _DEPARTMENTS_FALLBACK_URL, status_code=status.HTTP_303_SEE_OTHER)


def _departments_actor_allowed(request: Request, session: Session) -> dict[str, Any] | None:
    current_user = get_current_user(request, session)
    if current_user is None:
        return None
    selected_entity_id = get_session_entity_id(request)
    visible_keys = resolve_visible_menu_keys_v1(
        session, current_user["id"], current_user["login_email"], selected_entity_id
    )
    if "sessoes" not in visible_keys:
        return None
    return current_user


@router.post("/users/departments/save")
@track_config_transport_v1
async def save_department(request: Request) -> RedirectResponse:
    from appgenesis.admin_subprocesses.repositories.departments_repository import DepartmentsAdminRepository

    submitted_form = await request.form()
    mode = str(submitted_form.get("departments_mode") or "create").strip().lower()
    edit_key = str(submitted_form.get("original_departments_key") or "").strip() if mode == "edit" else ""
    return_url = str(submitted_form.get("departments_return_url") or "").strip()
    dynamic_values = {
        str(_name)[len("process_field__"):]: str(_value or "").strip()
        for _name, _value in submitted_form.multi_items()
        if str(_name or "").startswith("process_field__")
    }

    with SessionLocal() as session:
        current_user = _departments_actor_allowed(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        config = get_admin_subprocess_config("departamentos")
        menu_key = config.dynamic_fields_menu_key
        settings = get_sidebar_menu_settings(session, active_entity_id=get_session_entity_id(request))
        rules = next((item.get("process_quantity_fields") for item in settings if item.get("key") == menu_key), None)
        multiply_blocks = group_multiply_fields_v1(
            resolve_subprocess_section_fields_v1(menu_key, config.dynamic_fields_section_header_key, settings),
            rules,
            menu_key,
        )
        multiply_values, multiply_error = read_multiply_rows_v1(submitted_form, multiply_blocks)
        if multiply_error:
            return _departments_redirect(return_url, {"profile_error": multiply_error})
        dynamic_values.update(multiply_values)
        repo = DepartmentsAdminRepository(config)
        ok, reason, _saved_key = repo.save_row(
            session,
            {
                "label": str(submitted_form.get("departments_label") or "").strip(),
                "description": str(submitted_form.get("departments_description") or "").strip(),
                "status": str(submitted_form.get("departments_status") or "").strip(),
                "dynamic_values": dynamic_values,
            },
            context={"entity_id": get_session_entity_id(request)},
            edit_key=edit_key,
        )
        if not ok:
            return _departments_redirect(
                return_url,
                {"profile_error": _DEPARTMENTS_ERROR_MESSAGES.get(reason, "Não foi possível guardar o departamento.")},
            )
        session.commit()

    success = "Departamento atualizado com sucesso." if edit_key else "Departamento criado com sucesso."
    return _departments_redirect(return_url, {"profile_success": success})


@router.post("/users/departments/delete")
@track_config_transport_v1
async def delete_department(request: Request) -> RedirectResponse:
    from appgenesis.admin_subprocesses.repositories.departments_repository import DepartmentsAdminRepository

    submitted_form = await request.form()
    # Formulario de eliminar envia section_key (chave do departamento); departments_key e aceite tambem.
    key = str(submitted_form.get("departments_key") or submitted_form.get("section_key") or "").strip()
    return_url = str(submitted_form.get("departments_return_url") or "").strip()

    with SessionLocal() as session:
        current_user = _departments_actor_allowed(request, session)
        if current_user is None:
            return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)
        repo = DepartmentsAdminRepository(get_admin_subprocess_config("departamentos"))
        ok, reason = repo.delete_row(session, key, context={"entity_id": get_session_entity_id(request)})
        if not ok:
            return _departments_redirect(
                return_url,
                {"profile_error": _departments_delete_message_v1(reason)},
            )
        session.commit()

    return _departments_redirect(return_url, {"profile_success": "Departamento eliminado com sucesso."})
