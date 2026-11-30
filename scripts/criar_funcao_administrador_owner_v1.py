"""Cria/atualiza a funcao "Administrador (Owner)" e atribui-a a todos os Owners ativos.

Idempotente. Correr depois de criar um Owner novo:
    docker compose exec web python -m scripts.criar_funcao_administrador_owner_v1
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine

from appgenesis.services.owner_admin_function import ensure_owner_admin_function_v1


def main() -> None:
    load_dotenv()
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as connection:
        touched = ensure_owner_admin_function_v1(connection)
    print(f"Funcao Administrador (Owner) garantida em {touched} entidade(s).")


if __name__ == "__main__":
    main()
