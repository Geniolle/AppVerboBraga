"""Garante a funcao "Administrador (Owner)" e atribui-a aos Owners ativos (idempotente).

Correr quando ha um Owner novo (a interface ainda nao atribui a funcao automaticamente):
    python scripts/criar_funcao_administrador_owner_v1.py
Usa DATABASE_URL do ambiente.
"""

from __future__ import annotations

import os

from sqlalchemy import create_engine

from appgenesis.services.owner_admin_function import ensure_owner_admin_function_v1


def main() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as connection:
        total = ensure_owner_admin_function_v1(connection)
    print(f"Funcao Administrador (Owner) garantida em {total} entidade(s).")


if __name__ == "__main__":
    main()
