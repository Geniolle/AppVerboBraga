"""Login por entidade (fase 2 multi-tenant, docs/specs/modelo-dados-multi-tenant.md, seccao 6).

Regras:
- Credenciais sao (entity_id, login_email) + senha dessa entidade (entity_users).
- Senha so e validada contra a propria entidade. Nao usa o atalho de admin global
  de verify_login_password_v1.
- Entidade ou utilizador inativo nao entra e nao aparece na escolha.
- Com varias entidades candidatas, so sao devolvidas as que a senha confirma,
  para nao revelar em que entidades o e-mail existe.
- Sem password_hash (sem migracao de senhas) o login e recusado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import Entity, EntityUser, MemberEntity, User
from appgenesis.models.enums import MemberEntityStatus, UserAccountStatus
from appgenesis.services.passwords import hash_password, verify_password


@dataclass(frozen=True)
class EntityLoginResult:
    """Resultado de autenticacao.

    - user: entrada direta (uma unica entidade confirmada pela senha).
    - choices: entidades confirmadas pela senha, para o utilizador escolher.
    - ambiguous vazio e user None: credenciais invalidas (mensagem generica).
    """

    user: EntityUser | None = None
    choices: list[EntityUser] = field(default_factory=list)


def normalize_login_email(raw_email: str | None) -> str:
    return str(raw_email or "").strip().lower()


def _active_candidates(session: Session, login_email: str) -> list[EntityUser]:
    return list(
        session.scalars(
            select(EntityUser)
            .join(Entity, Entity.id == EntityUser.entity_id)
            .where(
                EntityUser.login_email == login_email,
                EntityUser.is_active.is_(True),
                EntityUser.account_status == UserAccountStatus.ACTIVE.value,
                EntityUser.password_hash.is_not(None),
                Entity.is_active.is_(True),
            )
            .order_by(EntityUser.entity_id.asc())
        ).all()
    )


def authenticate_entity_login(session: Session, raw_email: str, raw_password: str) -> EntityLoginResult:
    clean_email = normalize_login_email(raw_email)
    if not clean_email or not raw_password:
        return EntityLoginResult()

    confirmed = [
        candidate
        for candidate in _active_candidates(session, clean_email)
        if verify_password(raw_password, candidate.password_hash or "")
    ]

    if not confirmed:
        return EntityLoginResult()
    if len(confirmed) == 1:
        return EntityLoginResult(user=confirmed[0])
    return EntityLoginResult(choices=confirmed)


def set_entity_user_password(session: Session, entity_id: int, entity_user_id: int, raw_password: str) -> None:
    """Define a senha de um utilizador numa entidade. Nunca copia senha de outra entidade."""
    if not raw_password:
        raise ValueError("Senha vazia.")
    user = session.get(EntityUser, (entity_id, entity_user_id))
    if user is None:
        raise LookupError("Utilizador nao existe nesta entidade.")
    user.password_hash = hash_password(raw_password)
    legacy_user = resolve_legacy_user_for_entity_user(session, user)
    if legacy_user is not None:
        legacy_user.session_version = uuid4().hex


def has_entity_credentials(session: Session, raw_email: str) -> bool:
    """True se o e-mail tem login por entidade (entity_users). Decide o caminho de login."""
    clean_email = normalize_login_email(raw_email)
    if not clean_email:
        return False
    return session.scalar(select(EntityUser.id).where(EntityUser.login_email == clean_email).limit(1)) is not None


def active_entity_users_for_email(session: Session, raw_email: str) -> list[EntityUser]:
    """Logins ativos (utilizador e entidade) do e-mail, para envio de redefinicao por entidade."""
    return _active_candidates_for_reset(session, normalize_login_email(raw_email))


def _active_candidates_for_reset(session: Session, login_email: str) -> list[EntityUser]:
    if not login_email:
        return []
    return list(
        session.scalars(
            select(EntityUser)
            .join(Entity, Entity.id == EntityUser.entity_id)
            .where(
                EntityUser.login_email == login_email,
                EntityUser.is_active.is_(True),
                EntityUser.account_status == UserAccountStatus.ACTIVE.value,
                Entity.is_active.is_(True),
            )
            .order_by(EntityUser.entity_id.asc())
        ).all()
    )


def resolve_legacy_user_for_entity_user(session: Session, entity_user: EntityUser) -> User | None:
    """Ponte para a sessao atual (users.id global): mesmo e-mail e vinculo ativo na mesma entidade.

    Transitorio ate a fase F. Nao devolve utilizador sem vinculo ativo a esta entidade.
    """
    return session.scalar(
        select(User)
        .join(MemberEntity, MemberEntity.member_id == User.member_id)
        .where(
            func.lower(User.login_email) == entity_user.login_email,
            MemberEntity.entity_id == entity_user.entity_id,
            MemberEntity.status == MemberEntityStatus.ACTIVE.value,
        )
        .limit(1)
    )
