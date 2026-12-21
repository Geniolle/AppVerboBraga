"""Tipo de sistema do utilizador (User.system_type), lido uma vez por pedido.

Usado pelas regras de acesso que correm por capacidade do Adam. Sem memoria fora de um pedido.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from appgenesis.models import User
from appgenesis.services.request_cache import memo


@memo("user_system_type_v1")
def user_system_type_v1(session: Any, user_id: Any) -> str | None:
    return session.execute(select(User.system_type).where(User.id == user_id)).scalar_one_or_none()
