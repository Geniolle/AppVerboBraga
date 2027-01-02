from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings
from appgenesis.db.session import SessionLocal
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    actor_manages_only_member_functions_v1,
    list_assignable_functions_v1,
    set_user_function_keys_v1,
    user_functions_entity_id_v1,
)
from appgenesis.services.auth import is_admin_user
from appgenesis.services.navigation_context import (
    build_post_save_return_url_v1,
    build_return_url_v1,
    sanitize_admin_tab_v1,
)
from appgenesis.services.permissions import get_user_entity_permissions, is_entity_admin_v1
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.entity_scoped_sync import mirror_account_status
from appgenesis.services.user_member import member_status_for_user_account_status
from appgenesis.services.user_system import is_owner_system_v1, normalize_user_system_type_v1
from appgenesis.models import (
    Entity,
    MemberEntity,
    MemberEntityStatus,
    UserAccountStatus,
)
from appgenesis.repositories import user_repository as users_repo
from appgenesis.services.support_account import is_support_account_email

from appgenesis.routes.users.router import router
from appgenesis.routes.users.helpers import (
    _ensure_not_last_active_admin_for_member,
    _resolve_entity_from_user_email,
)
from appgenesis.services.permissions import is_entity_within_permissions


# ###################################################################################
# (1) VALIDACAO EXPLICITA DA ENTIDADE SELECIONADA
# ###################################################################################
def _clean_optional_form_value_v1(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""


def _resolve_explicit_user_entity_v1(
    session: Session,
    raw_entity_id: str,
    permissions: dict[str, Any],
) -> tuple[Entity | None, str]:
    clean_entity_id = (raw_entity_id or "").strip()
    if not clean_entity_id:
        return None, ""
    if not clean_entity_id.isdigit():
        return None, "Selecione uma entidade válida."

    parsed_entity_id = int(clean_entity_id)
    if not is_entity_within_permissions(parsed_entity_id, permissions):
        return None, "Não tem permissão para associar utilizador a esta entidade."

    entity = users_repo.get_active_entity(session, parsed_entity_id)
    if entity is None:
        return None, "Entidade selecionada não existe ou está inativa."
    return entity, ""

def _user_edit_return_hashes_v1(return_admin_tab: str) -> tuple[str, str]:
    """(hash com erro, hash com sucesso). Editar em Administradores do sistema volta a essa aba."""
    if sanitize_admin_tab_v1(return_admin_tab) == "admin_sistema":
        return "#system-admins-card", "#admin-system-admins-card"
    return "#edit-user-card", "#create-user-card"


@router.post("/users/update", response_class=HTMLResponse)
def update_user(
    request: Request,
    user_id: str = Form(...),
    full_name: str = Form(...),
    primary_phone: str = Form(...),
    email: str = Form(...),
    entity_id: str = Form(""),
    account_status: str = Form(UserAccountStatus.ACTIVE.value),
    system_profile: str = Form(""),
    return_menu: str = Form(""),
    return_admin_tab: str = Form(""),
    return_target: str = Form(""),
    user_function_keys: list[str] = Form([]),
    user_function_keys_present: str = Form(""),
) -> RedirectResponse:
    clean_user_id = user_id.strip()
    clean_full_name = full_name.strip()
    clean_primary_phone = primary_phone.strip()
    clean_email = email.strip().lower()
    clean_account_status = account_status.strip().lower()
    clean_entity_id = entity_id.strip()
    raw_system_profile = _clean_optional_form_value_v1(system_profile)
    edit_error_hash, edit_success_hash = _user_edit_return_hashes_v1(return_admin_tab)

    if not clean_user_id.isdigit():
        return RedirectResponse(
            url=build_return_url_v1(
                return_menu=return_menu,
                return_admin_tab=return_admin_tab,
                error="Utilizador inválido para edição.",
                default_menu="administrativo",
                default_admin_tab="utilizador",
                default_hash="#create-user-card",
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )
    parsed_user_id = int(clean_user_id)

    with SessionLocal() as session:
        current_user = get_current_user(request, session)
        if current_user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.",
                status_code=status.HTTP_302_FOUND,
            )
        selected_entity_id = get_session_entity_id(request)

        if not is_entity_admin_v1(session, current_user["id"], current_user["login_email"], selected_entity_id):
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="Apenas administradores podem editar utilizadores.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        entity_permissions = get_user_entity_permissions(
            session,
            current_user["id"],
            current_user["login_email"],
            selected_entity_id,
        )

        user = users_repo.get_user_scoped(session, parsed_user_id, selected_entity_id, entity_permissions)
        if user is not None and is_support_account_email(user.login_email):
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="A conta de suporte Genesis não pode ser editada.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )
        if user is None:
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="Utilizador não encontrado.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        clean_system_type = (
            normalize_user_system_type_v1(raw_system_profile)
            if raw_system_profile
            else normalize_user_system_type_v1(user.system_type)
        )

        # Auto-edicao: o administrador altera os proprios dados e as proprias funcoes (dentro das que
        # pode gerir). Nao altera o proprio tipo, estado ou entidade (forcados abaixo).
        is_self_edit = int(user.id) == int(current_user["id"])
        if is_self_edit:
            clean_system_type = normalize_user_system_type_v1(user.system_type)
            clean_account_status = str(user.account_status or clean_account_status)
            raw_system_profile = None

        if not is_self_edit and not users_repo.member_is_within_permissions(
            session,
            int(user.member_id),
            entity_permissions,
            system_admin_target=str(user.system_type or "") in users_repo.SYSTEM_ADMIN_TYPES,
            target_system_type=str(user.system_type or ""),
        ):
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="Sem permissão para editar este utilizador.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        member = user.member
        if member is None:
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="Membro associado ao utilizador não encontrado.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        errors: list[str] = []
        if not clean_full_name:
            errors.append("Nome completo é obrigatório.")
        if not clean_primary_phone:
            errors.append("Telefone principal é obrigatório.")
        if not clean_email:
            errors.append("Email é obrigatório.")
        if clean_account_status not in settings.ALLOWED_ACCOUNT_STATUS:
            errors.append("Estado de conta inválido.")
        # Admin de entidade (nao owner) nao atribui perfis de administrador.
        if not is_self_edit and not entity_permissions.get(
            "can_manage_tenant_structure", entity_permissions.get("can_manage_all_entities", False)
        ) and clean_system_type != "default":
            errors.append("Só o owner atribui o perfil Admin, Super User ou Legado.")

        # Entidade so pode ser alterada pelo owner; legado mantem a entidade atual.
        can_manage_tenant_structure = bool(
            entity_permissions.get("can_manage_tenant_structure", entity_permissions.get("can_manage_all_entities", False))
        )
        if not is_self_edit and not can_manage_tenant_structure and clean_entity_id.isdigit() and user.member_id:
            current_entity_ids = users_repo.get_active_entity_ids_for_member(session, user.member_id)
            if int(clean_entity_id) not in current_entity_ids:
                errors.append("Apenas o owner pode alterar a entidade do utilizador.")
        selected_entity = None
        entity_resolution_error = ""
        explicit_entity, explicit_entity_error = _resolve_explicit_user_entity_v1(
            session,
            clean_entity_id,
            entity_permissions,
        )
        if explicit_entity_error:
            errors.append(explicit_entity_error)
        elif explicit_entity is not None:
            selected_entity = explicit_entity
        else:
            selected_entity, entity_resolution_error = _resolve_entity_from_user_email(
                session,
                clean_email,
                entity_permissions,
            )
        # APPGENESIS_USER_UPDATE_KEEP_CURRENT_ENTITY_ON_EMAIL_RESOLUTION_FAIL_V10_START
        # Ao editar um utilizador existente, não devemos bloquear a atualização só porque
        # o domínio do email do utilizador não corresponde ao domínio/email da entidade.
        #
        # Regra:
        # 1. Se vier entity_id explícito e permitido, usa essa entidade.
        # 2. Se não for possível resolver pelo email, mantém a entidade já ligada ao membro.
        # 3. A entidade atual pode estar inativa; ainda assim deve ser mantida para permitir
        #    alteração de estado do utilizador sem forçar nova resolução por domínio.
        if selected_entity is None and not clean_entity_id:
            selected_entity = users_repo.get_first_linked_entity(
                session,
                member.id,
                None
                if entity_permissions.get("can_manage_all_entities")
                else sorted(set(entity_permissions.get("allowed_entity_ids") or set())),
            )

            if selected_entity is not None:
                entity_resolution_error = ""
        # APPGENESIS_USER_UPDATE_KEEP_CURRENT_ENTITY_ON_EMAIL_RESOLUTION_FAIL_V10_END


        if selected_entity is None and entity_resolution_error:
            errors.append(entity_resolution_error)

        if selected_entity is not None:
            if users_repo.find_other_member_id_by_email(session, clean_email, member.id, int(selected_entity.id)) is not None:
                errors.append("Já existe um membro com este email nesta entidade.")

            if users_repo.find_other_user_id_by_email(session, clean_email, user.id, int(selected_entity.id)) is not None:
                errors.append("Já existe um utilizador com este email de login nesta entidade.")

        if errors:
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error=" ".join(errors),
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash=edit_error_hash,
                    user_edit_id=str(parsed_user_id),
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        current_is_active_admin = (
            str(user.account_status or "").strip().lower() == UserAccountStatus.ACTIVE.value
            and is_admin_user(session, int(user.id), str(user.login_email or ""))
        )
        resulting_is_admin = (
            (bool(settings.ADMIN_LOGIN_EMAIL) and clean_email == settings.ADMIN_LOGIN_EMAIL)
            or is_owner_system_v1(clean_system_type)
        )
        resulting_is_active_admin = (
            clean_account_status == UserAccountStatus.ACTIVE.value and resulting_is_admin
        )
        if current_is_active_admin and not resulting_is_active_admin:
            can_change_admin_state, admin_state_error = _ensure_not_last_active_admin_for_member(
                session,
                int(user.member_id),
                int(user.id),
            )
            if not can_change_admin_state:
                return RedirectResponse(
                    url=build_return_url_v1(
                        return_menu=return_menu,
                        return_admin_tab=return_admin_tab,
                        error=admin_state_error,
                        default_menu="administrativo",
                        default_admin_tab="utilizador",
                        default_hash=edit_error_hash,
                        user_edit_id=str(parsed_user_id),
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

        member.full_name = clean_full_name
        member.primary_phone = clean_primary_phone
        member.email = clean_email
        user.login_email = clean_email
        status_changed = user.account_status != clean_account_status
        user.account_status = clean_account_status
        user.system_type = clean_system_type
        member.member_status = member_status_for_user_account_status(clean_account_status)

        if selected_entity is not None:
            member_links = users_repo.list_member_links(session, member.id)
            primary_link = member_links[0] if member_links else None
            if primary_link is None:
                session.add(
                    MemberEntity(
                        member_id=member.id,
                        entity_id=selected_entity.id,
                        status=MemberEntityStatus.ACTIVE.value,
                        entry_date=date.today(),
                    )
                )
            else:
                primary_link.entity_id = selected_entity.id
                primary_link.status = MemberEntityStatus.ACTIVE.value
                if primary_link.entry_date is None:
                    primary_link.entry_date = date.today()
                primary_link.exit_date = None

                for duplicate_link in member_links[1:]:
                    if int(duplicate_link.entity_id) != int(selected_entity.id):
                        continue
                    if duplicate_link.status != MemberEntityStatus.INACTIVE.value:
                        duplicate_link.status = MemberEntityStatus.INACTIVE.value
                    if duplicate_link.exit_date is None:
                        duplicate_link.exit_date = date.today()

        # Funcoes administrativas atribuidas (so quando o bloco veio no formulario).
        if _clean_optional_form_value_v1(user_function_keys_present) == "1" and selected_entity is not None:
            functions_entity_id = user_functions_entity_id_v1(
                session,
                int(selected_entity.id),
                admin_tab=sanitize_admin_tab_v1(return_admin_tab),
                entity_permissions=entity_permissions,
            )
            assignable_functions = list_assignable_functions_v1(
                session,
                functions_entity_id,
                member_profiles_only=actor_manages_only_member_functions_v1(entity_permissions),
            )
            functions_ok, _functions_reason = set_user_function_keys_v1(
                session,
                functions_entity_id,
                int(user.id),
                [value for value in user_function_keys if isinstance(value, str)]
                if isinstance(user_function_keys, list)
                else [],
                allowed_keys=[key for key, _label in assignable_functions],
            )
            if not functions_ok:
                session.rollback()
                return RedirectResponse(
                    url=build_return_url_v1(
                        return_menu=return_menu,
                        return_admin_tab=return_admin_tab,
                        error="Funções administrativas inválidas para a entidade do utilizador.",
                        default_menu="administrativo",
                        default_admin_tab="utilizador",
                        default_hash=edit_error_hash,
                        user_edit_id=str(parsed_user_id),
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

        try:
            # So quando o Estado muda: outra edicao nao reabre um login fechado na entidade.
            if status_changed:
                mirror_account_status(session, user)
            session.commit()
        except IntegrityError:
            session.rollback()
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="Não foi possível atualizar utilizador.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash=edit_error_hash,
                    user_edit_id=str(parsed_user_id),
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

    return RedirectResponse(
        url=build_post_save_return_url_v1(
            return_menu=return_menu,
            return_admin_tab=return_admin_tab,
            success="Utilizador atualizado com sucesso.",
            default_menu="administrativo",
            default_admin_tab="utilizador",
            default_hash=edit_success_hash,
        ),
        status_code=status.HTTP_303_SEE_OTHER,
    )
