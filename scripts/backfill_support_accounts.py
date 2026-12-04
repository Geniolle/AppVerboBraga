"""Cria a conta de suporte Genesis em todas as entidades que ainda nao a tem (idempotente).

Uso (servidor, dentro do container web):
    python scripts/backfill_support_accounts.py
"""

from __future__ import annotations

from appgenesis.db.session import SessionLocal
from appgenesis.services.support_account import backfill_support_accounts


def main() -> None:
    with SessionLocal() as session:
        created = backfill_support_accounts(session)
    print(f"Contas de suporte criadas: {created}")


if __name__ == "__main__":
    main()
