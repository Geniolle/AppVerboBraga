"""Conta de suporte Genesis: uma por entidade legado (usada pelo Owner durante a ligacao).

- Criada ao criar a entidade legado (e por backfill para as existentes).
- Sem senha conhecida e estado 'inactive': nunca entra sozinha. O Owner so chega a ela
  pela ligacao ativa (support_entity_links).
- Protegida: o legado nao edita nem elimina esta conta (ver is_support_account_email).
"""

from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import Entity, Member, MemberEntity, User
from appgenesis.models.enums import MemberEntityStatus, UserAccountStatus
from appgenesis.services.entity_scoped_sync import sync_entity_scoped_account
from appgenesis.services.passwords import hash_password

SUPPORT_ACCOUNT_FULL_NAME = "Suporte Genesis"
SUPPORT_ACCOUNT_DOMAIN = "suporte.genesis.invalid"


def support_login_email(entity_number: int) -> str:
    return f"suporte.{int(entity_number)}@{SUPPORT_ACCOUNT_DOMAIN}"


def is_support_account_email(email: str | None) -> bool:
    return str(email or "").strip().lower().endswith("@" + SUPPORT_ACCOUNT_DOMAIN)


def get_support_account(session: Session, entity_id: int) -> User | None:
    return session.scalar(
        select(User)
        .join(MemberEntity, MemberEntity.member_id == User.member_id)
        .where(
            MemberEntity.entity_id == int(entity_id),
            User.login_email.like(f"%@{SUPPORT_ACCOUNT_DOMAIN}"),
        )
        .limit(1)
    )


def ensure_support_account(session: Session, entity: Entity) -> User:
    """Cria a conta de suporte da entidade se ainda nao existir. Idempotente."""
    existing = get_support_account(session, int(entity.id))
    if existing is not None:
        return existing

    login_email = support_login_email(int(entity.entity_number))
    member = Member(
        full_name=SUPPORT_ACCOUNT_FULL_NAME,
        primary_phone="N/D",
        email=login_email,
        member_status="inactive",
    )
    session.add(member)
    session.flush()

    user = User(
        member_id=int(member.id),
        login_email=login_email,
        # Senha aleatoria descartada: ninguem conhece o valor e a conta esta inactive.
        password_hash=hash_password(secrets.token_urlsafe(32)),
        account_status=UserAccountStatus.INACTIVE.value,
        system_type="legado",
    )
    session.add(user)
    session.flush()

    session.add(
        MemberEntity(
            member_id=int(member.id),
            entity_id=int(entity.id),
            status=MemberEntityStatus.ACTIVE.value,
        )
    )
    session.flush()
    sync_entity_scoped_account(session, member, user)
    return user


def backfill_support_accounts(session: Session) -> int:
    """Cria a conta de suporte em todas as entidades que ainda nao a tem. Devolve quantas criou."""
    created = 0
    for entity in session.scalars(select(Entity).order_by(Entity.id.asc())).all():
        if get_support_account(session, int(entity.id)) is None:
            ensure_support_account(session, entity)
            created += 1
    session.commit()
    return created
