"""Sessoes do app: tokens, renovacao e aparelhos. docs/specs/api-app-v1.md

- Token de acesso: assinado, dura 15 minutos e so diz qual e o aparelho.
- Token de renovacao: aleatorio, muda a cada uso; na BD fica so o hash.
- Quem e o utilizador e o que pode fazer le-se da BD em cada pedido, com as regras do site
  (get_current_user): conta inativa, palavra-passe nova ou vinculo retirado fecham o app.
"""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from time import time
from types import SimpleNamespace
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings
from appgenesis.domains.auth.use_cases import LoginSuccess
from appgenesis.models import Entity
from appgenesis.models.mobile_push import MobilePushDevice
from appgenesis.models.mobile_session import MobileSession
from appgenesis.services.session import credential_version, get_current_user, get_session_entity_id

ACCESS_SECONDS = 15 * 60
# Sem uso durante 30 dias, ou 180 dias depois do login, volta a pedir a palavra-passe.
IDLE_SECONDS = 30 * 24 * 3600
ABSOLUTE_SECONDS = 180 * 24 * 3600
# A resposta da renovacao pode perder-se na rede: o token anterior ainda serve durante este tempo.
ROTATION_GRACE_SECONDS = 60
# Por conta, somando todas as entidades. Ao passar o limite fecha-se o aparelho ha mais tempo sem uso.
MAX_DEVICES = 10


@dataclass(frozen=True)
class MobileTokens:
    access_token: str
    refresh_token: str
    expires_in: int


@dataclass(frozen=True)
class MobileActor:
    """Quem fez o pedido, ja validado."""

    session_id: str
    user_id: int
    login_email: str
    full_name: str
    entity_id: int
    entity_name: str
    entity_logo_url: str
    entity_user_id: int | None


# ###################################################################################
# (1) TOKENS
# ###################################################################################
def _digest(purpose: str, value: str) -> str:
    return hmac.digest(settings.APP_SECRET_KEY.encode(), f"mobile-{purpose}-v1:{value}".encode(), "sha256").hex()


def _access_token(session_id: str, now: int) -> str:
    payload = f"{session_id}.{now + ACCESS_SECONDS}"
    return f"{payload}.{_digest('access', payload)}"


def _access_session_id(token: str, now: int) -> str | None:
    session_id, _, rest = str(token or "").partition(".")
    raw_expiry, _, signature = rest.partition(".")
    expected = _digest("access", f"{session_id}.{raw_expiry}")
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        return None
    return session_id if int(raw_expiry) > now else None


# ###################################################################################
# (2) QUEM E O UTILIZADOR (REGRAS DO SITE)
# ###################################################################################
def _is_open(row: MobileSession | None, now: int) -> bool:
    return (
        row is not None
        and row.revoked_at is None
        and row.expires_at > now
        and row.created_at + ABSOLUTE_SECONDS > now
    )


def _load_actor(session: Session, row: MobileSession) -> MobileActor | None:
    # O mesmo formato da sessao do site, sem cookie: assim valem todas as validacoes de get_current_user.
    request = SimpleNamespace(session={
        "user_id": row.user_id,
        "session_version": row.session_version,
        "credential_version": row.credential_version,
        "entity_id": row.entity_id,
        "entity_user_id": row.entity_user_id,
        "entity_credential": [row.entity_id, row.entity_user_id, row.entity_credential_version],
    })
    user = get_current_user(request, session)
    # Sem acesso a entidade do login, o site passa para outra entidade; o app pede novo login.
    if user is None or get_session_entity_id(request) != row.entity_id or "entity_user_id" not in request.session:
        return None
    return MobileActor(
        session_id=row.id,
        user_id=int(user["id"]),
        login_email=str(user["login_email"]),
        full_name=str(user["full_name"] or ""),
        entity_id=int(row.entity_id),
        entity_name=str(request.session.get("entity_name") or ""),
        entity_logo_url=str(request.session.get("entity_logo_url") or ""),
        entity_user_id=user["entity_user_id"],
    )


def authenticate_access_token(session: Session, token: str) -> MobileActor | None:
    now = int(time())
    session_id = _access_session_id(token, now)
    row = session.get(MobileSession, session_id) if session_id else None
    return _load_actor(session, row) if _is_open(row, now) else None


# ###################################################################################
# (3) ABRIR, RENOVAR E FECHAR
# ###################################################################################
def open_mobile_session(session: Session, login: LoginSuccess, device: dict[str, Any]) -> tuple[MobileTokens, MobileActor | None]:
    now = int(time())
    # Limpeza dos aparelhos desta conta que ja nao servem.
    session.execute(
        delete(MobileSession).where(
            MobileSession.user_id == login.user.id,
            or_(MobileSession.revoked_at.is_not(None), MobileSession.expires_at <= now),
        )
    )
    keep = (
        select(MobileSession.id).where(MobileSession.user_id == login.user.id)
        .order_by(MobileSession.last_seen_at.desc(), MobileSession.created_at.desc(), MobileSession.id)
        .limit(MAX_DEVICES - 1)
    )
    session.execute(
        delete(MobileSession).where(
            MobileSession.user_id == login.user.id, MobileSession.id.not_in(session.scalars(keep).all())
        )
    )
    entity_id, entity_user_id, entity_version = login.entity_credential
    session_id, secret = secrets.token_hex(16), secrets.token_urlsafe(32)
    row = MobileSession(
        id=session_id,
        user_id=login.user.id,
        entity_id=int(entity_id),
        entity_user_id=int(entity_user_id),
        session_version=login.user.session_version,
        credential_version=credential_version(login.user.password_hash),
        entity_credential_version=entity_version,
        refresh_hash=_digest("refresh", secret),
        rotated_at=now,
        device_name=" ".join(str(device.get("name") or "").split())[:80],
        platform=str(device.get("platform") or "")[:20],
        app_version=str(device.get("app_version") or "")[:20],
        created_at=now,
        last_seen_at=now,
        expires_at=now + IDLE_SECONDS,
    )
    session.add(row)
    session.commit()
    return MobileTokens(_access_token(session_id, now), f"{session_id}.{secret}", ACCESS_SECONDS), _load_actor(session, row)


def rotate_refresh_token(session: Session, token: str) -> MobileTokens | None:
    """Troca o token de renovacao. Um token antigo ou inventado fecha o aparelho: pode ter sido copiado."""
    now = int(time())
    session_id, _, secret = str(token or "").partition(".")
    if not session_id.isalnum():
        return None
    row = session.scalar(select(MobileSession).where(MobileSession.id == session_id).with_for_update())
    if not _is_open(row, now):
        session.rollback()
        return None
    received = _digest("refresh", secret)
    is_current = hmac.compare_digest(received, row.refresh_hash)
    is_retry = (
        row.previous_refresh_hash is not None
        and hmac.compare_digest(received, row.previous_refresh_hash)
        and now - row.rotated_at <= ROTATION_GRACE_SECONDS
    )
    if not (is_current or is_retry) or _load_actor(session, row) is None:
        row.revoked_at = now
        session.commit()
        return None
    if is_current:
        # Numa repeticao o anterior e a hora ficam: o tempo de tolerancia nao se renova.
        row.previous_refresh_hash, row.rotated_at = row.refresh_hash, now
    new_secret = secrets.token_urlsafe(32)
    row.refresh_hash = _digest("refresh", new_secret)
    row.last_seen_at, row.expires_at = now, now + IDLE_SECONDS
    session.commit()
    return MobileTokens(_access_token(session_id, now), f"{session_id}.{new_secret}", ACCESS_SECONDS)


def close_with_refresh_token(session: Session, token: str) -> bool:
    """Sair do app. Usa o token de renovacao: o de acesso dura 15 minutos e pode ja ter expirado."""
    session_id, _, secret = str(token or "").partition(".")
    if not session_id.isalnum():
        return False
    row = session.scalar(select(MobileSession).where(MobileSession.id == session_id).with_for_update())
    received = _digest("refresh", secret)
    # O anterior tambem serve: a ultima renovacao pode ter-se perdido na rede.
    if row is None or not any(
        hmac.compare_digest(received, known) for known in (row.refresh_hash, row.previous_refresh_hash) if known
    ):
        session.rollback()
        return False
    row.revoked_at = row.revoked_at or int(time())
    # Sair deste aparelho desliga o aviso dele: a sessão fechada não recebe mais pushes.
    session.execute(update(MobilePushDevice).where(MobilePushDevice.session_id == row.id).values(enabled=False, updated_at=int(time())))
    session.commit()
    return True


def _own_open_sessions(actor: MobileActor) -> Any:
    """Todos os aparelhos da conta, tambem os que entraram por outra entidade."""
    return select(MobileSession).where(
        MobileSession.user_id == actor.user_id,
        MobileSession.revoked_at.is_(None),
        MobileSession.expires_at > int(time()),
    )


def list_devices(session: Session, actor: MobileActor) -> list[dict[str, Any]]:
    rows = session.scalars(
        _own_open_sessions(actor).order_by(MobileSession.last_seen_at.desc(), MobileSession.id)
    ).all()
    names = select(Entity.id, Entity.name).where(Entity.id.in_({row.entity_id for row in rows}))
    entity_names = {entity_id: name for entity_id, name in session.execute(names)}
    return [
        {
            "id": row.id,
            "name": row.device_name,
            "platform": row.platform,
            "app_version": row.app_version,
            "entity_name": entity_names.get(row.entity_id) or "",
            "created_at": row.created_at,
            "last_seen_at": row.last_seen_at,
            "current": row.id == actor.session_id,
        }
        for row in rows
    ]


def revoke_device(session: Session, actor: MobileActor, device_id: str) -> bool:
    """So aparelhos da propria conta. Vale no pedido seguinte desse aparelho."""
    clean_id = str(device_id or "")
    if not clean_id.isalnum():
        return False
    row = session.scalar(_own_open_sessions(actor).where(MobileSession.id == clean_id))
    if row is None:
        return False
    row.revoked_at = int(time())
    session.commit()
    return True


__all__ = [
    "ACCESS_SECONDS",
    "MAX_DEVICES",
    "MobileActor",
    "MobileTokens",
    "authenticate_access_token",
    "close_with_refresh_token",
    "list_devices",
    "open_mobile_session",
    "revoke_device",
    "rotate_refresh_token",
]
