from __future__ import annotations

from appgenesis.services.request_cache import memo
from appgenesis.services.user_system_type import user_system_type_v1

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings
from appgenesis.models import Entity, MemberEntity, MemberEntityStatus, User
from appgenesis.services.support_entity_links import active_link_entity_ids

@memo("owner_entity_exists")
def owner_entity_exists(session: Session) -> bool:
    # ###################################################################################
    # (1) CONSIDERAR APENAS OWNER ATIVA
    # ###################################################################################
    # Uma Owner inativa nao pode bloquear o fallback administrativo global.
    owner_id = session.scalar(
        select(Entity.id)
       .where(
            Entity.profile_scope == settings.ENTITY_PROFILE_SCOPE_OWNER,
            Entity.is_active.is_(True),
        )
       .limit(1)
    )
    return owner_id is not None

@memo("user_has_owner_entity_membership")
def user_has_owner_entity_membership(session: Session, user_id: int) -> bool:
    owner_link_id = session.scalar(
        select(MemberEntity.id)
       .join(Entity, Entity.id == MemberEntity.entity_id)
       .join(User, User.member_id == MemberEntity.member_id)
       .where(
            User.id == user_id,
            MemberEntity.status == MemberEntityStatus.ACTIVE.value,
            Entity.profile_scope == settings.ENTITY_PROFILE_SCOPE_OWNER,
            Entity.is_active.is_(True),
        )
       .limit(1)
    )
    return owner_link_id is not None

@memo("_get_user_linked_entity_rows")
def _get_user_linked_entity_rows(
    session: Session,
    user_id: int,
    *,
    require_active_entity: bool = True,
) -> list[tuple[int, str]]:
    # Uma consulta: vinculos ativos + profile_scope de cada entidade (ja existia o JOIN com entities).
    stmt = (
        select(MemberEntity.entity_id, Entity.profile_scope)
       .join(User, User.member_id == MemberEntity.member_id)
       .join(Entity, Entity.id == MemberEntity.entity_id)
       .where(
            User.id == user_id,
            MemberEntity.status == MemberEntityStatus.ACTIVE.value,
        )
       .order_by(MemberEntity.id.asc())
    )
    if require_active_entity:
        stmt = stmt.where(Entity.is_active.is_(True))

    ordered_rows: list[tuple[int, str]] = []
    seen_ids: set[int] = set()
    for raw_id, raw_scope in session.execute(stmt).all():
        parsed_id = int(raw_id)
        if parsed_id in seen_ids:
            continue
        seen_ids.add(parsed_id)
        ordered_rows.append((parsed_id, str(raw_scope or "").strip().lower()))
    return ordered_rows


def _get_user_linked_entity_ids(
    session: Session,
    user_id: int,
    *,
    require_active_entity: bool = True,
) -> list[int]:
    return [entity_id for entity_id, _scope in _get_user_linked_entity_rows(
        session, user_id, require_active_entity=require_active_entity,
    )]


def linked_entity_profile_scope_v1(session: Session, user_id: int, entity_id: int) -> str | None:
    """profile_scope de uma entidade ligada ao utilizador, sem consulta extra. None se nao ligada."""
    for linked_id, scope in _get_user_linked_entity_rows(session, user_id, require_active_entity=True):
        if linked_id == entity_id:
            return scope
    return None

def support_link_entity_ids_for_user(session: Session, user_id: int) -> set[int]:
    """Entidades legado com ligacao de suporte ativa, liberadas ao Owner. Vazio para os demais."""
    if not user_has_owner_entity_membership(session, user_id):
        return set()
    return active_link_entity_ids(session)


@memo("get_user_entity_permissions")
def get_user_entity_permissions(
    session: Session,
    user_id: int,
    login_email: str,
    selected_entity_id: int | None = None,
) -> dict[str, Any]:
    from appgenesis.services.auth import is_admin_user

    is_admin = is_admin_user(session, user_id, login_email)
    has_owner_membership = user_has_owner_entity_membership(session, user_id)
    has_bootstrap_owner_gap = is_admin and not owner_entity_exists(session)

    # Owner é gestora da estrutura do tenant, não administradora global dos dados das entidades Legado.
    # can_manage_tenant_structure = pode criar/gerir estrutura (entidades, admins iniciais),
    # mas NÃO autoriza leitura de dados operacionais das entidades Legado.
    can_manage_tenant_structure = is_admin and (has_owner_membership or has_bootstrap_owner_gap)
    can_create_legacy_entities = can_manage_tenant_structure
    can_create_legacy_admin_users = can_manage_tenant_structure

    linked_entity_ids = _get_user_linked_entity_ids(
        session,
        user_id,
        require_active_entity=True,
    )
    linked_entity_ids_set = set(linked_entity_ids)
    support_link_ids = support_link_entity_ids_for_user(session, user_id)

    resolved_selected_entity_id: int | None = None
    if selected_entity_id is not None:
        selected_entity = session.get(Entity, selected_entity_id)
        if selected_entity is not None and selected_entity.is_active:
            if (
                can_manage_tenant_structure
                or selected_entity_id in linked_entity_ids_set
                or selected_entity_id in support_link_ids
            ):
                resolved_selected_entity_id = int(selected_entity_id)
    if resolved_selected_entity_id is None and linked_entity_ids:
        resolved_selected_entity_id = linked_entity_ids[0]
    if resolved_selected_entity_id is None and can_manage_tenant_structure:
        first_active_entity_id = session.scalar(
            select(Entity.id)
           .where(Entity.is_active.is_(True))
           .order_by(Entity.name.asc())
           .limit(1)
        )
        if first_active_entity_id is not None:
            resolved_selected_entity_id = int(first_active_entity_id)

    # Owner dentro de entidade legado com ligacao de suporte ativa: so leitura, sem gestao do tenant.
    support_read_only = (
        resolved_selected_entity_id is not None
        and resolved_selected_entity_id in support_link_ids
        and resolved_selected_entity_id not in linked_entity_ids_set
    )
    if support_read_only:
        can_manage_tenant_structure = False
        can_create_legacy_entities = False
        can_create_legacy_admin_users = False

    # allowed_structure_entity_ids: escopo estrutural do tenant.
    # Gestora do tenant vê todas as entidades para administração estrutural.
    # Entidades Legado veem apenas a própria entidade.
    if can_manage_tenant_structure:
        allowed_structure_entity_ids = {
            int(raw_id) for raw_id in session.execute(select(Entity.id)).scalars().all()
        }
    elif resolved_selected_entity_id is not None:
        allowed_structure_entity_ids = {resolved_selected_entity_id}
    else:
        allowed_structure_entity_ids = set()

    # allowed_data_entity_ids: escopo de dados operacionais.
    # Determinado pelas entidades onde o utilizador tem vínculo ativo,
    # independentemente de ser gestora do tenant.
    # A gestora do tenant NÃO acede automaticamente a dados operacionais das entidades Legado.
    if support_read_only:
        allowed_data_entity_ids: set[int] = {int(resolved_selected_entity_id)}
    elif linked_entity_ids_set:
        allowed_data_entity_ids = linked_entity_ids_set
    elif resolved_selected_entity_id is not None:
        # Fallback para bootstrap gap ou utilizadores sem vínculo ativo
        allowed_data_entity_ids = {resolved_selected_entity_id}
    else:
        allowed_data_entity_ids = set()

    return {
        "is_admin": bool(is_admin),
        "has_owner_membership": bool(has_owner_membership),
        "can_manage_tenant_structure": bool(can_manage_tenant_structure),
        "can_create_legacy_entities": bool(can_create_legacy_entities),
        "can_create_legacy_admin_users": bool(can_create_legacy_admin_users),
        "selected_entity_id": resolved_selected_entity_id,
        "support_read_only": bool(support_read_only),
        "allowed_data_entity_ids": allowed_data_entity_ids,
        "allowed_structure_entity_ids": allowed_structure_entity_ids,
        # Aliases deprecated — mantidos para compatibilidade enquanto migração não é completa
        "can_manage_all_entities": bool(can_manage_tenant_structure),
        "allowed_entity_ids": allowed_structure_entity_ids,
    }

@memo("is_entity_admin_v1")
def is_entity_admin_v1(
    session: Session,
    user_id: int,
    login_email: str,
    entity_id: int | None,
) -> bool:
    """Pode gerir utilizadores, funcoes e perfis da entidade da sessao?

    So quem tem system_type 'owner' ou 'legado' E cujas funcoes lhe dao o menu Administrativo
    nessa entidade. Nao ha atalho para o Owner: tambem precisa da funcao (ex.: Administrador
    (Owner)). Membros ('default') nunca, mesmo com o menu. Sem entidade, nunca.
    """
    from appgenesis.services.access_filter import resolve_allowed_menu_keys_v1

    if entity_id is None:
        return False
    system_type = str(
        user_system_type_v1(session, user_id) or ""
    ).strip().lower()
    if system_type not in {"owner", "legado"}:
        return False
    allowed = resolve_allowed_menu_keys_v1(session, entity_id=entity_id, user_system_type=system_type, user_id=user_id)
    return "administrativo" in allowed


def is_entity_within_permissions(entity_id: int, permissions: dict[str, Any]) -> bool:
    if permissions.get("can_manage_tenant_structure") or permissions.get("can_manage_all_entities"):
        return True
    allowed_ids = permissions.get("allowed_structure_entity_ids") or permissions.get("allowed_entity_ids") or set()
    return int(entity_id) in allowed_ids

__all__ = [
    "owner_entity_exists",
    "user_has_owner_entity_membership",
    "_get_user_linked_entity_ids",
    "_get_user_linked_entity_rows",
    "get_user_entity_permissions",
    "is_entity_within_permissions",
    "is_entity_admin_v1",
]
