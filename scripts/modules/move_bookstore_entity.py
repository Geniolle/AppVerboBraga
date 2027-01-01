"""Muda a livraria de uma entidade para outra. docs/specs/livraria-entidades-v1.md

Passam os livros, as listas, as compras, o stock comprado, as formas de pagamento, as definicoes e as campanhas.
As vendas, as caixas, os check-ins, os pontos e os vouchers sao de teste: apagam-se, e o stock volta ao que as compras
e as contagens dao. O modulo passa a estar ativo so na entidade nova, e a antiga fica a comprar nela.

Sem --gravar so simula: faz tudo e desfaz. Fazer um backup antes de gravar.

    python scripts/modules/move_bookstore_entity.py --de 1001 --para 1000 --loja "Verbo Shop" --vendas 8 --caixas 3
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import delete, func, select, text, update  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from appgenesis.models import (  # noqa: E402
    BookstoreBuyerEntity, BookstoreCashMovement, BookstoreCashSession, BookstoreCheckin, BookstorePoint,
    BookstoreProduct, BookstoreSale, BookstoreSaleLine, BookstoreSalePayment, BookstoreSettings, BookstoreStockMovement,
    BookstoreVoucher, Entity, EntityModuleEntitlement,
)
from appgenesis.models.base import Base  # noqa: E402
from appgenesis.modules.bookstore.buyers import has_store, save_served_entities  # noqa: E402
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY  # noqa: E402
from scripts.modules.setup_bookstore import activate  # noqa: E402

TABLES = [
    table for table in Base.metadata.sorted_tables if table.name.startswith("bookstore_") and "entity_id" in table.c]
# Pela ordem em que se podem apagar.
TEST_ROWS = (
    BookstoreCashMovement, BookstoreStockMovement, BookstorePoint, BookstoreSalePayment, BookstoreSaleLine,
    BookstoreSale, BookstoreVoucher, BookstoreCheckin, BookstoreCashSession,
)
FROM_SALES = ("sale", "void")


class MoveError(Exception):
    """A mudanca nao se pode fazer. Nada fica gravado."""


# ###################################################################################
# (1) CONTAR
# ###################################################################################
def count_rows(session: Session, entity_id: int) -> dict[str, int]:
    return {
        table.name.removeprefix("bookstore_"): session.scalar(
            select(func.count()).select_from(table).where(table.c.entity_id == entity_id))
        for table in TABLES
    }


def _moved(session: Session, product_ids: Any) -> dict[int, int]:
    movement = BookstoreStockMovement
    return dict(session.execute(
        select(movement.product_id, func.sum(movement.quantity)).where(movement.product_id.in_(product_ids))
        .group_by(movement.product_id)).all())


def _products(session: Session, entity_id: int) -> dict[int, tuple[int, Any]]:
    product = BookstoreProduct
    return {key: (stock, cost) for key, stock, cost in session.execute(
        select(product.id, product.stock_quantity, product.average_cost).where(product.entity_id == entity_id))}


# ###################################################################################
# (2) MUDAR
# ###################################################################################
def _delete_test_rows(session: Session, entity_id: int) -> None:
    for model in TEST_ROWS:
        query = delete(model).where(model.entity_id == entity_id)
        if model is BookstoreStockMovement:
            query = query.where(model.kind.in_(FROM_SALES))
        if model is BookstoreCheckin:
            # Os da Cantina ficam: as vendas dela ligam-se a eles.
            query = query.where(model.shop == "livraria")
        session.execute(query.execution_options(synchronize_session=False))
    products = _products(session, entity_id)
    moved = _moved(session, products)
    for key in products:
        session.execute(update(BookstoreProduct).where(BookstoreProduct.id == key)
                        .values(stock_quantity=moved.get(key, 0)).execution_options(synchronize_session=False))


def _links(session: Session) -> list[tuple[str, str]]:
    """As ligacoes entre as tabelas da livraria: levam a entidade, e so voltam a estar certas no fim."""
    return [tuple(row) for row in session.execute(text(
        "SELECT conrelid::regclass::text, conname FROM pg_constraint WHERE contype = 'f' "
        "AND conrelid::regclass::text = ANY(:names) AND confrelid::regclass::text = ANY(:names)"
    ), {"names": [table.name for table in TABLES]})]


def _change_entity(session: Session, old_id: int, new_id: int) -> None:
    postgres = session.get_bind().dialect.name == "postgresql"
    links = _links(session) if postgres else []
    for table, name in links:
        session.execute(text(f"ALTER TABLE {table} ALTER CONSTRAINT {name} DEFERRABLE INITIALLY DEFERRED"))
    if not postgres:
        session.execute(text("PRAGMA defer_foreign_keys = ON"))
    for table in TABLES:
        session.execute(update(table).where(table.c.entity_id == old_id).values(entity_id=new_id))
    if postgres:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    for table, name in links:
        session.execute(text(f"ALTER TABLE {table} ALTER CONSTRAINT {name} NOT DEFERRABLE"))


def move(
    session: Session, old_number: int, new_number: int, store_name: str, sales: int, cash_sessions: int,
) -> tuple[dict[str, int], dict[str, int]]:
    """Devolve as contagens antes e depois. Nao faz commit.

    sales e cash_sessions: quantas se mandou apagar. Havendo outras, alguem vendeu entretanto e para.
    """
    entities = {row.entity_number: row for row in session.scalars(
        select(Entity).where(Entity.entity_number.in_((old_number, new_number))).order_by(Entity.id).with_for_update())}
    if len(entities) != 2:
        raise MoveError("Uma das entidades não existe.")
    old_id, new_id = entities[old_number].id, entities[new_number].id
    if entities[new_number].profile_scope != "owner":
        raise MoveError("Só a entidade Owner pode vender a pessoas de outras entidades.")
    if not has_store(session, old_id):
        raise MoveError(f"A livraria não está ativa na entidade Nº {old_number}.")
    before = count_rows(session, old_id)
    if any(count_rows(session, new_id).values()):
        raise MoveError(f"A entidade Nº {new_number} já tem dados da livraria.")
    if session.scalar(select(func.count()).select_from(BookstoreBuyerEntity)):
        raise MoveError("Já há entidades a comprar numa loja.")
    if (before["sales"], before["cash_sessions"]) != (sales, cash_sessions):
        raise MoveError(f"Há {before['sales']} vendas e {before['cash_sessions']} caixas, e não {sales} e {cash_sessions}.")
    costs = {key: cost for key, (_, cost) in _products(session, old_id).items()}

    _delete_test_rows(session, old_id)
    _change_entity(session, old_id, new_id)
    session.expire_all()
    if session.get(BookstoreSettings, new_id) is None:
        session.add(BookstoreSettings(entity_id=new_id))
        session.flush()
    session.get(BookstoreSettings, new_id).store_name = store_name
    session.scalar(select(EntityModuleEntitlement).where(
        EntityModuleEntitlement.entity_id == old_id, EntityModuleEntitlement.module_key == BOOKSTORE_MODULE_KEY,
    )).status = "inactive"
    activate(session, new_number)
    session.flush()
    save_served_entities(session, new_id, [str(old_number)])

    after, products = count_rows(session, new_id), _products(session, new_id)
    moved = _moved(session, products)
    kept = {name: count for name, count in before.items()
            if name not in {model.__tablename__.removeprefix("bookstore_") for model in TEST_ROWS}}
    problems = [
        *(name for name, count in kept.items() if after[name] != count and name != "settings"),
        *(f"livro {key}" for key, (stock, cost) in products.items()
          if stock != moved.get(key, 0) or cost != costs[key]),
        *(name for name, count in count_rows(session, old_id).items() if count),
    ]
    if problems:
        raise MoveError(f"As contas não batem certo: {', '.join(problems)}.")
    return before, after


# ###################################################################################
# (3) COMANDO
# ###################################################################################
def main() -> None:
    from appgenesis.db.session import SessionLocal

    parser = argparse.ArgumentParser(description="Muda a livraria de uma entidade para outra.")
    parser.add_argument("--de", type=int, required=True, metavar="Nº")
    parser.add_argument("--para", type=int, required=True, metavar="Nº")
    parser.add_argument("--loja", required=True, help="Nome da loja")
    parser.add_argument("--vendas", type=int, required=True, help="Quantas vendas de teste se apagam")
    parser.add_argument("--caixas", type=int, required=True, help="Quantas caixas de teste se apagam")
    parser.add_argument("--gravar", action="store_true", help="Sem isto, so simula")
    arguments = parser.parse_args()
    with SessionLocal() as session:
        if session.get_bind().dialect.name == "postgresql":
            session.execute(text("SET LOCAL lock_timeout = '10s'"))
        try:
            before, after = move(
                session, arguments.de, arguments.para, arguments.loja, arguments.vendas, arguments.caixas)
        except MoveError as error:
            session.rollback()
            raise SystemExit(str(error)) from error
        for name, count in before.items():
            print(f"{name}: {count} na Nº {arguments.de}, {after[name]} na Nº {arguments.para}")
        stock = session.scalar(select(func.sum(BookstoreProduct.stock_quantity)))
        print(f"Livros em stock: {stock}")
        if arguments.gravar:
            session.commit()
            print("Gravado.")
        else:
            session.rollback()
            print("Simulação: nada ficou gravado.")


if __name__ == "__main__":
    main()
