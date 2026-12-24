"""Diretorio de acesso da entidade: o "@entidade" opcional do login (docs/specs/modelo-dados-multi-tenant.md, seccao 6)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.config.settings import is_production
from appgenesis.models import Entity

LOGIN_DIRECTORY_COOKIE_V1 = "appgenesis_entity_directory"
_COOKIE_MAX_AGE = 60 * 60 * 24 * 365
_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{1,28})[a-z0-9]")


def normalize_login_directory_v1(value: Any) -> str:
    return str(value or "").strip().lstrip("@").strip().lower()


def is_valid_login_directory_v1(clean_value: str) -> bool:
    return _PATTERN.fullmatch(clean_value) is not None


def find_entity_by_login_directory_v1(session: Session, raw_value: Any) -> Entity | None:
    """Entidade ativa com este diretorio. Valor vazio ou mal escrito nunca encontra nada."""
    clean_value = normalize_login_directory_v1(raw_value)
    if not is_valid_login_directory_v1(clean_value):
        return None
    return session.scalar(
        select(Entity).where(Entity.login_directory == clean_value, Entity.is_active.is_(True))
    )


def validate_login_directory_v1(
    session: Session, clean_value: str, *, ignore_entity_id: int | None = None
) -> str:
    """Mensagem de erro para a ficha da entidade; vazio quando o valor pode ser guardado."""
    if not clean_value:
        return ""
    if not is_valid_login_directory_v1(clean_value):
        return "Diretório de acesso inválido. Use 3 a 30 letras sem acento, números ou hífen."
    stmt = select(Entity.id).where(Entity.login_directory == clean_value)
    if ignore_entity_id is not None:
        stmt = stmt.where(Entity.id != int(ignore_entity_id))
    if session.scalar(stmt.limit(1)) is not None:
        return "Já existe outra entidade com este diretório de acesso."
    return ""


def build_login_directory_v1(session: Session, name: Any, *, ignore_entity_id: int | None = None) -> str:
    """Diretorio livre a partir do nome da entidade: todas tem um, mesmo quando o campo fica vazio."""
    plain = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii").lower()
    base = re.sub(r"[^a-z0-9]", "", plain)[:26]
    if len(base) < 3:
        base = "entidade"
    value, number = base, 2
    while validate_login_directory_v1(session, value, ignore_entity_id=ignore_entity_id):
        value, number = f"{base}-{number}", number + 1
    return value


def remembered_login_directory_v1(request: Request) -> str:
    clean_value = normalize_login_directory_v1(request.cookies.get(LOGIN_DIRECTORY_COOKIE_V1))
    return clean_value if is_valid_login_directory_v1(clean_value) else ""


def remember_login_directory_v1(request: Request, response: Response, raw_value: Any) -> None:
    """Guarda o diretorio neste navegador; com valor vazio esquece o que estava guardado."""
    clean_value = normalize_login_directory_v1(raw_value)
    if is_valid_login_directory_v1(clean_value):
        response.set_cookie(
            LOGIN_DIRECTORY_COOKIE_V1,
            clean_value,
            max_age=_COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=is_production(),
        )
    elif LOGIN_DIRECTORY_COOKIE_V1 in request.cookies:
        response.delete_cookie(LOGIN_DIRECTORY_COOKIE_V1)
