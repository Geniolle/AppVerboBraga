from __future__ import annotations

from fastapi import Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.exc import IntegrityError

from appgenesis.db.session import SessionLocal
from appgenesis.services.auth import is_admin_user
from appgenesis.services.navigation_context import build_return_url_v1
from appgenesis.services.permissions import get_user_entity_permissions, is_entity_admin_v1
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.models import User, UserAccountStatus
from appgenesis.repositories import user_repository as users_repo
from appgenesis.services.support_account import is_support_account_email

from appgenesis.routes.users.router import router
from appgenesis.routes.users.helpers import _ensure_not_last_active_admin_for_member


@router.post("/users/delete", response_class=HTMLResponse)
def delete_user(
    request: Request,
    user_id: str = Form(...),
    return_menu: str = Form(""),
    return_admin_tab: str = Form(""),
    return_target: str = Form(""),
) -> RedirectResponse:
    clean_user_id = user_id.strip()
    if not clean_user_id.isdigit():
        return RedirectResponse(
            url=build_return_url_v1(
                return_menu=return_menu,
                return_admin_tab=return_admin_tab,
                error="Utilizador inválido para eliminação.",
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
                    error="Apenas administradores podem eliminar utilizadores.",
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

        target_account = session.get(User, parsed_user_id)
        if target_account is not None and is_support_account_email(target_account.login_email):
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="A conta de suporte Genesis não pode ser eliminada.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        if parsed_user_id == int(current_user["id"]):
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="Não é permitido eliminar o próprio utilizador ligado.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        user = users_repo.get_user_scoped(session, parsed_user_id, selected_entity_id, entity_permissions)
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

        if not users_repo.member_is_within_permissions(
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
                    error="Sem permissão para eliminar este utilizador.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

        # Impede eliminação do último administrador ativo
        target_is_active_admin = (
            str(user.account_status or "").strip().lower() == UserAccountStatus.ACTIVE.value
            and is_admin_user(session, int(user.id), str(user.login_email or ""))
        )
        if target_is_active_admin:
            can_delete_admin, admin_delete_error = _ensure_not_last_active_admin_for_member(
                session,
                int(user.member_id),
                int(user.id),
            )
            if not can_delete_admin:
                return RedirectResponse(
                    url=build_return_url_v1(
                        return_menu=return_menu,
                        return_admin_tab=return_admin_tab,
                        error=admin_delete_error,
                        default_menu="administrativo",
                        default_admin_tab="utilizador",
                        default_hash="#create-user-card",
                    ),
                    status_code=status.HTTP_303_SEE_OTHER,
                )

        member_id = int(user.member_id)

        # Eliminar o utilizador
        session.delete(user)
        session.flush()

        # Sem outros utilizadores: apagar ligações de entidade e o próprio membro
        if users_repo.count_users_for_member(session, member_id) == 0:
            users_repo.delete_member_with_links(session, member_id)

        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return RedirectResponse(
                url=build_return_url_v1(
                    return_menu=return_menu,
                    return_admin_tab=return_admin_tab,
                    error="Não foi possível eliminar o utilizador. Verifique se não existem dependências.",
                    default_menu="administrativo",
                    default_admin_tab="utilizador",
                    default_hash="#create-user-card",
                ),
                status_code=status.HTTP_303_SEE_OTHER,
            )

    return RedirectResponse(
        url=build_return_url_v1(
            return_menu=return_menu,
            return_admin_tab=return_admin_tab,
            success="Utilizador eliminado com sucesso.",
            default_menu="administrativo",
            default_admin_tab="utilizador",
            default_hash="#create-user-card",
        ),
        status_code=status.HTTP_303_SEE_OTHER,
    )
