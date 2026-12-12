from __future__ import annotations

import hmac
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings
from appgenesis.models import Entity, Member, MemberEntity, MemberEntityStatus, User, UserAccountStatus
from appgenesis.models.entity_scoped import EntityUser
from appgenesis.services.permissions import get_user_entity_permissions, support_link_entity_ids_for_user


def credential_version(password_hash: str | None) -> str:
    message = f"session-credential-v1:{password_hash or ''}"
    return hmac.digest(settings.APP_SECRET_KEY.encode(), message.encode(), "sha256").hex()


def set_authenticated_session(
    request: Request,
    user: User,
    full_name: str,
    entity_credential: tuple[int, int, str] | None = None,
) -> None:
    request.session["user_id"] = user.id
    request.session["user_name"] = full_name
    request.session["user_email"] = user.login_email
    request.session["credential_version"] = credential_version(user.password_hash)
    request.session["session_version"] = user.session_version
    request.session.pop("support_link_entity_id", None)
    request.session.pop("entity_user_id", None)
    request.session.pop("entity_credential", None)
    if entity_credential is not None:
        request.session["entity_user_id"] = entity_credential[1]
        request.session["entity_credential"] = list(entity_credential)

def get_session_user_id(request: Request) -> int | None:
    raw_user_id = request.session.get("user_id")
    if isinstance(raw_user_id, int):
        return raw_user_id
    if isinstance(raw_user_id, str) and raw_user_id.isdigit():
        return int(raw_user_id)
    return None

def get_support_link_session_entity_id(request: Request) -> int | None:
    raw_value = request.session.get("support_link_entity_id")
    if isinstance(raw_value, int):
        return raw_value
    if isinstance(raw_value, str) and raw_value.isdigit():
        return int(raw_value)
    return None

def get_session_entity_id(request: Request) -> int | None:
    raw_entity_id = request.session.get("entity_id")
    if isinstance(raw_entity_id, int):
        return raw_entity_id
    if isinstance(raw_entity_id, str) and raw_entity_id.isdigit():
        return int(raw_entity_id)
    return None

def set_session_entity_context(request: Request, entity_context: dict[str, Any] | None) -> None:
    if entity_context is None:
        request.session.pop("entity_id", None)
        request.session.pop("entity_name", None)
        request.session.pop("entity_logo_url", None)
        return

    request.session["entity_id"] = int(entity_context["id"])
    request.session["entity_name"] = str(entity_context.get("name") or "")
    request.session["entity_logo_url"] = str(entity_context.get("logo_url") or "")

def get_entity_context_for_user(
    session: Session,
    user_id: int,
    login_email: str,
    entity_id: int | None = None,
) -> dict[str, Any] | None:
    permissions = get_user_entity_permissions(
        session,
        user_id,
        login_email,
        entity_id,
    )
    can_manage_tenant_structure = bool(permissions.get("can_manage_tenant_structure", permissions.get("can_manage_all_entities", False)))

    if entity_id is not None:
        selected_entity = session.get(Entity, entity_id)
        if selected_entity is None or not selected_entity.is_active:
            return None

        if can_manage_tenant_structure:
            return {
                "id": int(selected_entity.id),
                "name": selected_entity.name or "",
                "logo_url": selected_entity.logo_url or "",
            }

        if entity_id in support_link_entity_ids_for_user(session, user_id):
            return {
                "id": int(selected_entity.id),
                "name": selected_entity.name or "",
                "logo_url": selected_entity.logo_url or "",
            }

        has_membership = session.execute(
            select(MemberEntity.id)
           .join(User, User.member_id == MemberEntity.member_id)
           .where(
                User.id == user_id,
                MemberEntity.entity_id == entity_id,
                MemberEntity.status == MemberEntityStatus.ACTIVE.value,
            )
           .limit(1)
        ).scalar_one_or_none()
        if has_membership is None:
            return None

        return {
            "id": int(selected_entity.id),
            "name": selected_entity.name or "",
            "logo_url": selected_entity.logo_url or "",
        }

    linked_entity = session.execute(
        select(Entity.id, Entity.name, Entity.logo_url)
       .join(MemberEntity, MemberEntity.entity_id == Entity.id)
       .join(User, User.member_id == MemberEntity.member_id)
       .where(
            User.id == user_id,
            MemberEntity.status == MemberEntityStatus.ACTIVE.value,
            Entity.is_active.is_(True),
        )
       .order_by(MemberEntity.id.asc())
       .limit(1)
    ).one_or_none()
    if linked_entity is not None:
        return {
            "id": int(linked_entity.id),
            "name": linked_entity.name or "",
            "logo_url": linked_entity.logo_url or "",
        }

    if can_manage_tenant_structure:
        first_active_entity = session.execute(
            select(Entity.id, Entity.name, Entity.logo_url)
           .where(Entity.is_active.is_(True))
           .order_by(Entity.name.asc())
           .limit(1)
        ).one_or_none()
        if first_active_entity is not None:
            return {
                "id": int(first_active_entity.id),
                "name": first_active_entity.name or "",
                "logo_url": first_active_entity.logo_url or "",
            }

    return None

def get_entity_user_number(session: Session, entity_id: int | None, login_email: str | None) -> int | None:
    """ID do utilizador dentro da entidade (entity_users.id, sequencial por entidade)."""
    clean_email = str(login_email or "").strip().lower()
    if entity_id is None or not clean_email:
        return None
    return session.execute(
        select(EntityUser.id)
        .where(EntityUser.entity_id == int(entity_id), EntityUser.login_email == clean_email)
        .limit(1)
    ).scalar_one_or_none()


def _entity_user_matches_session(session: Session, request: Request, user_id: int, login_email: str) -> bool:
    """entity_user_id da sessao so vale se (entity_id, entity_user_id) existe, esta ativo, tem o mesmo e-mail
    e o utilizador legado tem vinculo ativo a essa entidade."""
    entity_id = get_session_entity_id(request)
    raw_entity_user_id = request.session.get("entity_user_id")
    if entity_id is None or not str(raw_entity_user_id or "").isdigit():
        return False
    entity_user = session.get(EntityUser, (entity_id, int(raw_entity_user_id)))
    if (
        entity_user is None
        or not entity_user.is_active
        or entity_user.account_status != UserAccountStatus.ACTIVE.value
        or entity_user.login_email != str(login_email or "").strip().lower()
    ):
        return False
    has_link = session.execute(
        select(MemberEntity.id)
       .join(User, User.member_id == MemberEntity.member_id)
       .where(
            User.id == user_id,
            MemberEntity.entity_id == entity_id,
            MemberEntity.status == MemberEntityStatus.ACTIVE.value,
        )
       .limit(1)
    ).scalar_one_or_none()
    return has_link is not None

def get_current_user(request: Request, session: Session) -> dict[str, Any] | None:
    user_id = get_session_user_id(request)
    if user_id is None:
        return None

    row = session.execute(
        select(User.id, User.login_email, User.account_status, User.password_hash, User.session_version, Member.full_name)
       .join(Member, Member.id == User.member_id)
       .where(User.id == user_id)
    ).one_or_none()

    version = request.session.get("credential_version", "")
    if (
        row is None
        or row.account_status != UserAccountStatus.ACTIVE.value
        or request.session.get("session_version") != row.session_version
        or not hmac.compare_digest(version, credential_version(row.password_hash))
    ):
        request.session.clear()
        return None

    # Validate the original login credential even after the active entity changes.
    entity_credential = request.session.get("entity_credential")
    if entity_credential is not None:
        entity_id, entity_user_id, entity_version = entity_credential
        entity_user = session.get(EntityUser, (entity_id, entity_user_id))
        if (
            entity_user is None
            or not entity_user.is_active
            or entity_user.account_status != UserAccountStatus.ACTIVE.value
            or not hmac.compare_digest(entity_version, credential_version(entity_user.password_hash))
        ):
            request.session.clear()
            return None

    linked_session_entity_id = get_support_link_session_entity_id(request)
    if linked_session_entity_id is not None and linked_session_entity_id not in support_link_entity_ids_for_user(
        session, row.id
    ):
        request.session.pop("support_link_entity_id", None)
        if get_session_entity_id(request) == linked_session_entity_id:
            request.session.pop("entity_id", None)
    elif linked_session_entity_id is not None and get_session_entity_id(request) != linked_session_entity_id:
        # Ligacao ativa manda na entidade selecionada (evita entidade do proprio Owner com flag de suporte).
        request.session["entity_id"] = linked_session_entity_id

    if request.session.get("entity_user_id") is not None and not _entity_user_matches_session(
        session, request, row.id, row.login_email
    ):
        request.session.pop("entity_user_id", None)
        request.session.pop("entity_id", None)

    selected_entity_context = get_entity_context_for_user(
        session,
        row.id,
        row.login_email,
        get_session_entity_id(request),
    )
    if selected_entity_context is None:
        selected_entity_context = get_entity_context_for_user(
            session,
            row.id,
            row.login_email,
            None,
        )
    set_session_entity_context(request, selected_entity_context)

    return {
        "id": row.id,
        "full_name": row.full_name,
        "login_email": row.login_email,
        # ID que o utilizador ve: o da entidade ativa (repete-se entre entidades). users.id e so interno.
        # Regra: docs/specs/id-utilizador-por-entidade-v1.md
        "entity_user_id": get_entity_user_number(session, get_session_entity_id(request), row.login_email),
    }

__all__ = [
    "get_session_user_id",
    "get_session_entity_id",
    "set_session_entity_context",
    "get_entity_context_for_user",
    "get_current_user",
    "get_entity_user_number",
]
