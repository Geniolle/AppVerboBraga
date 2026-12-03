"""Leituras por entidade (fatia B). Toda consulta recebe entity_id; nunca busca so por id."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import EntityMember, EntityUser, MemberEntity, User
from appgenesis.models.enums import MemberEntityStatus


def get_entity_user(session: Session, entity_id: int, entity_user_id: int) -> EntityUser | None:
    return session.get(EntityUser, (int(entity_id), int(entity_user_id)))


def get_entity_user_by_email(session: Session, entity_id: int, login_email: str) -> EntityUser | None:
    clean_email = str(login_email or "").strip().lower()
    if not clean_email:
        return None
    return session.scalar(
        select(EntityUser).where(
            EntityUser.entity_id == int(entity_id),
            EntityUser.login_email == clean_email,
        )
    )


def list_entity_users(session: Session, entity_id: int) -> list[EntityUser]:
    return list(
        session.scalars(
            select(EntityUser).where(EntityUser.entity_id == int(entity_id)).order_by(EntityUser.id.asc())
        ).all()
    )


def count_entity_users(session: Session, entity_id: int) -> int:
    return int(
        session.scalar(select(func.count()).select_from(EntityUser).where(EntityUser.entity_id == int(entity_id)))
        or 0
    )


def get_user_scoped(
    session: Session,
    user_id: int,
    entity_id: int | None,
    permissions: dict[str, Any],
) -> User | None:
    """Utilizador legado por id, visivel ao ator.

    - Gestor do tenant (owner): mantem a regra atual de gestao de contas (sem dados de entidade).
    - Outros: so se o utilizador tiver vinculo ativo com a entidade selecionada na sessao.
      Sem entidade selecionada, nao devolve nada (falha fechada).
    """
    user = session.get(User, int(user_id))
    if user is None:
        return None

    if permissions.get("can_manage_tenant_structure", permissions.get("can_manage_all_entities")):
        return user

    if entity_id is None:
        return None

    linked = session.scalar(
        select(MemberEntity.id).where(
            MemberEntity.member_id == int(user.member_id),
            MemberEntity.entity_id == int(entity_id),
            MemberEntity.status == MemberEntityStatus.ACTIVE.value,
        ).limit(1)
    )
    return user if linked is not None else None


def get_entity_member_for_legacy(session: Session, entity_id: int, legacy_member_id: int) -> EntityMember | None:
    """Pessoa desta entidade ligada ao members.id legado (fatia D). Nunca devolve pessoa de outra entidade."""
    return session.scalar(
        select(EntityMember).where(
            EntityMember.entity_id == int(entity_id),
            EntityMember.legacy_member_id == int(legacy_member_id),
            EntityMember.deleted_at.is_(None),
        )
    )


def get_entity_member_for_entity_user(session: Session, entity_user: EntityUser) -> EntityMember | None:
    return session.get(EntityMember, (int(entity_user.entity_id), int(entity_user.member_id)))
