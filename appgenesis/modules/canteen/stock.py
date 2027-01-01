"""Stock e custo medio da Cantina. docs/specs/cantina-pos-v1.md

So este ficheiro escreve stock_quantity e average_cost, sempre com um movimento na mesma transacao.
Um menu combinado nao tem stock: mexe-se sempre nos artigos que o compoem.
Custo NULL e desconhecido; zero e o custo certo de um artigo doado.
Nenhuma funcao faz commit. Ordem dos bloqueios, igual para todos: entidade e depois artigos, por id.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import (
    CanteenProduct, CanteenPurchase, CanteenPurchaseLine, CanteenSale, CanteenSaleLine, CanteenStockMovement,
)
from appgenesis.modules.bookstore.catalog import CatalogError, lock_entity, parse_price
from appgenesis.modules.bookstore.stock import (
    EXIT_KINDS, Actor, CountInput, parse_quantity, parse_reason, round_cost,
)


# ###################################################################################
# (1) MOVIMENTOS
# ###################################################################################
def lock_products(session: Session, entity_id: int, numbers: Iterable[int | None]) -> dict[int, CanteenProduct]:
    """Bloqueia a entidade e os artigos, com o stock acabado de ler da base de dados."""
    lock_entity(session, entity_id)
    wanted = set(numbers)
    rows = session.scalars(
        select(CanteenProduct)
        .where(CanteenProduct.entity_id == entity_id, CanteenProduct.number.in_(wanted - {None}))
        .order_by(CanteenProduct.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(rows) != len(wanted):
        raise CatalogError("Escolha os artigos da lista.")
    return {row.number: row for row in rows}


def lock_stocked(session: Session, entity_id: int, numbers: Iterable[int | None]) -> dict[int, CanteenProduct]:
    """O mesmo, para compras, contagens e saidas: recusa os menus, que nao tem stock."""
    products = lock_products(session, entity_id, numbers)
    for product in products.values():
        if product.is_pack:
            raise CatalogError(f"{product.title} é um combo e não tem stock. Escolha os artigos do combo.")
    return products


def add_movement(
    session: Session, product: CanteenProduct, kind: str, quantity: int, actor: Actor, **origin: Any
) -> None:
    """Regista a entrada (positiva) ou saida (negativa) e muda o stock. O artigo ja tem de estar bloqueado."""
    session.add(
        CanteenStockMovement(
            entity_id=product.entity_id, product_id=product.id, kind=kind, quantity=quantity,
            created_by_user_id=actor.user_id, created_by_name=actor.name,
            **{"unit_cost": product.average_cost, **origin},
        )
    )
    product.stock_quantity += quantity
    session.flush()


def refresh_average_cost(session: Session, product: CanteenProduct) -> None:
    """Custo medio refeito a partir dos movimentos, pela ordem em que foram registados.

    So as compras o mudam, doacoes incluidas, a custo zero. As anuladas nao contam, mesmo que entretanto tenham saido
    artigos. Um artigo contado sem compras vale o custo indicado na contagem, se alguem o indicou. Uma venda anulada
    devolve artigos, nao custo. Enquanto uma compra que veio a ser anulada esteve ativa, as contagens copiaram o custo
    dela: esse custo tambem nao conta.
    """
    movements = session.execute(
        select(
            CanteenStockMovement.kind, CanteenStockMovement.quantity, CanteenStockMovement.unit_cost,
            CanteenPurchase.voided_at,
        )
        .outerjoin(CanteenPurchaseLine, CanteenPurchaseLine.id == CanteenStockMovement.purchase_line_id)
        .outerjoin(CanteenPurchase, CanteenPurchase.id == CanteenPurchaseLine.purchase_id)
        .where(CanteenStockMovement.product_id == product.id)
        .order_by(CanteenStockMovement.id)
    ).all()
    stock, voided_open = 0, 0
    average: Decimal | None = None
    for kind, quantity, unit_cost, voided_at in movements:
        if voided_at is not None:
            voided_open += 1 if kind == "purchase" else -1
            continue
        if kind == "purchase":
            # Sem artigos em stock, ou sem custo conhecido, vale o custo desta compra.
            known = stock > 0 and average is not None
            average = round_cost((stock * average + quantity * unit_cost) / (stock + quantity)) if known else unit_cost
        elif kind == "adjustment" and quantity > 0 and average is None and not voided_open:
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
    product = lock_stocked(session, entity_id, [number])[number]
    if amount > product.stock_quantity:
        raise CatalogError(f"{product.title}: só há {product.stock_quantity} em stock.")
    add_movement(session, product, kind, -amount, actor, reason=why)


def register_count(
    session: Session, entity_id: int, counts: list[CountInput], reason: str, actor: Actor
) -> int:
    """Acerta o stock pela contagem. Devolve quantos artigos mudaram. Linhas por preencher nao contam."""
    filled = [count for count in counts if count.counted.strip()]
    if not filled:
        raise CatalogError("Escreva a quantidade contada de pelo menos um artigo.")
    if len({count.product_number for count in filled}) != len(filled):
        raise CatalogError("O mesmo artigo aparece duas vezes na contagem.")
    products = lock_stocked(session, entity_id, [count.product_number for count in filled])
    # Antes de qualquer outro erro: a pagina volta com o stock novo e estes artigos tem de ser contados outra vez.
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
        difference = parse_quantity(count.counted, minimum=0) - product.stock_quantity
        if not difference:
            continue
        cost = product.average_cost
        if difference > 0 and cost is None and count.unit_cost.strip():
            # Sem custo indicado, o artigo fica com custo desconhecido e a margem diz que falta.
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
) -> list[tuple[CanteenStockMovement, CanteenProduct, int | None, int | None]]:
    """Os mais recentes primeiro, com o artigo e o numero da compra ou da venda de onde vieram."""
    query = (
        select(CanteenStockMovement, CanteenProduct, CanteenPurchase.number, CanteenSale.number)
        .join(CanteenProduct, CanteenProduct.id == CanteenStockMovement.product_id)
        .outerjoin(CanteenPurchaseLine, CanteenPurchaseLine.id == CanteenStockMovement.purchase_line_id)
        .outerjoin(CanteenPurchase, CanteenPurchase.id == CanteenPurchaseLine.purchase_id)
        .outerjoin(CanteenSaleLine, CanteenSaleLine.id == CanteenStockMovement.sale_line_id)
        .outerjoin(CanteenSale, CanteenSale.id == CanteenSaleLine.sale_id)
        .where(CanteenStockMovement.entity_id == entity_id)
    )
    if product_number is not None:
        query = query.where(CanteenProduct.number == product_number)
    return [tuple(row) for row in session.execute(query.order_by(CanteenStockMovement.id.desc()).limit(limit))]


def stock_differences(session: Session, entity_id: int) -> list[tuple[str, int, int]]:
    """Artigos em que o stock nao e a soma dos movimentos: (nome, stock, soma). Deve estar sempre vazio."""
    total = func.coalesce(func.sum(CanteenStockMovement.quantity), 0)
    return [
        tuple(row)
        for row in session.execute(
            select(CanteenProduct.title, CanteenProduct.stock_quantity, total)
            .outerjoin(CanteenStockMovement, CanteenStockMovement.product_id == CanteenProduct.id)
            .where(CanteenProduct.entity_id == entity_id)
            .group_by(CanteenProduct.id)
            .having(CanteenProduct.stock_quantity != total)
            .order_by(CanteenProduct.title)
        )
    ]


__all__ = [
    "Actor", "CountInput", "EXIT_KINDS", "add_movement", "list_movements", "lock_products", "lock_stocked",
    "parse_quantity", "parse_reason", "refresh_average_cost", "register_count", "register_exit", "round_cost",
    "stock_differences",
]
