"""Stock e custo medio da Livraria. docs/specs/livraria-pos-v1.md

So este ficheiro escreve stock_quantity e average_cost, sempre com um movimento na mesma transacao.
Nenhuma funcao faz commit. Ordem dos bloqueios, igual para todos: entidade e depois livros, por id.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import (
    BookstoreProduct, BookstorePurchase, BookstorePurchaseLine, BookstoreSale, BookstoreSaleLine, BookstoreStockMovement,
)
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity, parse_price

COST_STEP = Decimal("0.0001")
EXIT_KINDS = ("loss", "gift")
MAX_QUANTITY = 99999


@dataclass(frozen=True)
class Actor:
    """Quem fez. Fica o nome do momento."""

    user_id: int
    name: str


@dataclass(frozen=True)
class CountInput:
    """Um livro contado. seen e o stock que a pessoa via quando contou."""

    product_number: int | None
    seen: str
    counted: str
    unit_cost: str = ""


def round_cost(value: Decimal) -> Decimal:
    return value.quantize(COST_STEP, ROUND_HALF_UP)


def parse_quantity(value: str, minimum: int = 1) -> int:
    clean = str(value or "").strip()
    if not re.fullmatch(r"[0-9]{1,5}", clean) or int(clean) < minimum:
        raise CatalogError(f"A quantidade tem de ser um número inteiro, de {minimum} a {MAX_QUANTITY}.")
    return int(clean)


def parse_reason(value: str) -> str:
    clean = clean_text(value, 500, "Motivo")
    if not clean:
        raise CatalogError("Indique o motivo.")
    return clean


# ###################################################################################
# (1) MOVIMENTOS
# ###################################################################################
def lock_products(session: Session, entity_id: int, numbers: Iterable[int | None]) -> dict[int, BookstoreProduct]:
    """Bloqueia a entidade e os livros, com o stock acabado de ler da base de dados."""
    lock_entity(session, entity_id)
    wanted = set(numbers)
    rows = session.scalars(
        select(BookstoreProduct)
        .where(BookstoreProduct.entity_id == entity_id, BookstoreProduct.number.in_(wanted - {None}))
        .order_by(BookstoreProduct.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(rows) != len(wanted):
        raise CatalogError("Escolha os livros da lista.")
    return {row.number: row for row in rows}


def add_movement(
    session: Session, product: BookstoreProduct, kind: str, quantity: int, actor: Actor, **origin: Any
) -> None:
    """Regista a entrada (positiva) ou saida (negativa) e muda o stock. O livro ja tem de estar bloqueado."""
    session.add(
        BookstoreStockMovement(
            entity_id=product.entity_id, product_id=product.id, kind=kind, quantity=quantity,
            created_by_user_id=actor.user_id, created_by_name=actor.name,
            **{"unit_cost": product.average_cost, **origin},
        )
    )
    product.stock_quantity += quantity
    session.flush()


def refresh_average_cost(session: Session, product: BookstoreProduct) -> None:
    """Custo medio refeito a partir dos movimentos, pela ordem em que foram registados.

    So as compras o mudam. As anuladas nao contam, mesmo que entretanto tenham saido livros.
    Um livro contado sem compras vale o custo indicado na contagem. Uma venda anulada devolve livros, nao custo.
    Enquanto uma compra que veio a ser anulada
    esteve ativa, as contagens copiaram o custo dela: esse custo tambem nao conta.
    """
    movements = session.execute(
        select(
            BookstoreStockMovement.kind, BookstoreStockMovement.quantity, BookstoreStockMovement.unit_cost,
            BookstorePurchase.voided_at,
        )
        .outerjoin(BookstorePurchaseLine, BookstorePurchaseLine.id == BookstoreStockMovement.purchase_line_id)
        .outerjoin(BookstorePurchase, BookstorePurchase.id == BookstorePurchaseLine.purchase_id)
        .where(BookstoreStockMovement.product_id == product.id)
        .order_by(BookstoreStockMovement.id)
    ).all()
    stock, average, voided_open = 0, Decimal(0), 0
    for kind, quantity, unit_cost, voided_at in movements:
        if voided_at is not None:
            voided_open += 1 if kind == "purchase" else -1
            continue
        if kind == "purchase":
            # Sem livros na estante, ou sem custo conhecido, vale o custo desta compra.
            known = stock > 0 and average > 0
            average = round_cost((stock * average + quantity * unit_cost) / (stock + quantity)) if known else unit_cost
        elif kind == "adjustment" and quantity > 0 and not average and not voided_open:
            average = unit_cost
        stock += quantity
    product.average_cost = average
    session.flush()


# ###################################################################################
# (2) PERDAS, OFERTAS E CONTAGEM
# ###################################################################################
def register_exit(
    session: Session, entity_id: int, number: int | None, kind: str, quantity: str, reason: str, actor: Actor
) -> None:
    if kind not in EXIT_KINDS:
        raise CatalogError("Escolha o tipo de saída.")
    amount, why = parse_quantity(quantity), parse_reason(reason)
    product = lock_products(session, entity_id, [number])[number]
    if amount > product.stock_quantity:
        raise CatalogError(f"{product.title}: só há {product.stock_quantity} em stock.")
    add_movement(session, product, kind, -amount, actor, reason=why)


def register_count(
    session: Session, entity_id: int, counts: list[CountInput], reason: str, actor: Actor
) -> int:
    """Acerta o stock pela contagem. Devolve quantos livros mudaram. Linhas por preencher nao contam."""
    filled = [count for count in counts if count.counted.strip()]
    if not filled:
        raise CatalogError("Escreva a quantidade contada de pelo menos um livro.")
    if len({count.product_number for count in filled}) != len(filled):
        raise CatalogError("O mesmo livro aparece duas vezes na contagem.")
    products = lock_products(session, entity_id, [count.product_number for count in filled])
    # Antes de qualquer outro erro: a pagina volta com o stock novo e estes livros tem de ser contados outra vez.
    moved = [
        f"{product.title} (agora {product.stock_quantity})"
        for count in filled
        if count.seen.strip() != str((product := products[count.product_number]).stock_quantity)
    ]
    if moved:
        raise CatalogError(f"O stock mudou entretanto. Conte outra vez: {', '.join(moved)}.")
    why = parse_reason(reason)
    changed = 0
    for count in filled:
        product = products[count.product_number]
        counted = parse_quantity(count.counted, minimum=0)
        difference = counted - product.stock_quantity
        if not difference:
            continue
        cost = product.average_cost
        if counted and difference > 0 and not cost:
            # Sem isto o livro entrava a custo zero e a margem das vendas saia errada.
            cost = parse_price(count.unit_cost, f"o custo de {product.title}")
        add_movement(session, product, "adjustment", difference, actor, reason=why, unit_cost=cost)
        refresh_average_cost(session, product)
        changed += 1
    return changed


# ###################################################################################
# (3) LEITURA
# ###################################################################################
def list_movements(
    session: Session, entity_id: int, limit: int, product_number: int | None = None
) -> list[tuple[BookstoreStockMovement, BookstoreProduct, int | None, int | None]]:
    """Os mais recentes primeiro, com o livro e o numero da compra ou da venda de onde vieram."""
    query = (
        select(BookstoreStockMovement, BookstoreProduct, BookstorePurchase.number, BookstoreSale.number)
        .join(BookstoreProduct, BookstoreProduct.id == BookstoreStockMovement.product_id)
        .outerjoin(BookstorePurchaseLine, BookstorePurchaseLine.id == BookstoreStockMovement.purchase_line_id)
        .outerjoin(BookstorePurchase, BookstorePurchase.id == BookstorePurchaseLine.purchase_id)
        .outerjoin(BookstoreSaleLine, BookstoreSaleLine.id == BookstoreStockMovement.sale_line_id)
        .outerjoin(BookstoreSale, BookstoreSale.id == BookstoreSaleLine.sale_id)
        .where(BookstoreStockMovement.entity_id == entity_id)
    )
    if product_number is not None:
        query = query.where(BookstoreProduct.number == product_number)
    return [tuple(row) for row in session.execute(query.order_by(BookstoreStockMovement.id.desc()).limit(limit))]


def stock_differences(session: Session, entity_id: int) -> list[tuple[str, int, int]]:
    """Livros em que o stock nao e a soma dos movimentos: (titulo, stock, soma). Deve estar sempre vazio."""
    total = func.coalesce(func.sum(BookstoreStockMovement.quantity), 0)
    return [
        tuple(row)
        for row in session.execute(
            select(BookstoreProduct.title, BookstoreProduct.stock_quantity, total)
            .outerjoin(BookstoreStockMovement, BookstoreStockMovement.product_id == BookstoreProduct.id)
            .where(BookstoreProduct.entity_id == entity_id)
            .group_by(BookstoreProduct.id)
            .having(BookstoreProduct.stock_quantity != total)
            .order_by(BookstoreProduct.title)
        )
    ]


__all__ = [
    "Actor", "CountInput", "EXIT_KINDS", "add_movement", "list_movements", "lock_products", "parse_quantity",
    "parse_reason", "refresh_average_cost", "register_count", "register_exit", "round_cost", "stock_differences",
]
