"""Todas as entidades passam a ter diretorio de acesso: as que nao tem recebem um a partir do nome.

Mesma regra de build_login_directory_v1 (services/login_directory.py); a migracao nao importa codigo da app.
Nao altera os diretorios ja definidos.

Revision ID: entity_login_directory02
Revises: entity_login_directory01
"""

from __future__ import annotations

import re
import unicodedata

import sqlalchemy as sa
from alembic import context, op

revision = "entity_login_directory02"
down_revision = "entity_login_directory01"
branch_labels = None
depends_on = None


def _base(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii").lower()
    base = re.sub(r"[^a-z0-9]", "", plain)[:26]
    return base if len(base) >= 3 else "entidade"


def upgrade() -> None:
    if context.is_offline_mode():
        return
    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, name, login_directory FROM entities ORDER BY id")).all()
    used = {row.login_directory for row in rows if row.login_directory}
    for row in rows:
        if row.login_directory:
            continue
        base = _base(row.name)
        value, number = base, 2
        while value in used:
            value, number = f"{base}-{number}", number + 1
        used.add(value)
        connection.execute(
            sa.text("UPDATE entities SET login_directory = :value WHERE id = :id"), {"value": value, "id": row.id}
        )


def downgrade() -> None:
    # Os diretorios criados aqui podem ja estar em uso: ficam como estao.
    pass
