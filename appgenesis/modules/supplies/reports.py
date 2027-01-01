"""Relatorios das Mercadorias: stock atual, movimentos do periodo e falta comprar. docs/specs/mercadorias-v1.md

So leitura. Um registo anulado nao conta: o que ele moveu e o que a anulacao repos somam zero.
O periodo e o formato do relatorio sao os da Livraria.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import Department, SuppliesDocument, SuppliesMovement, SuppliesProduct
from appgenesis.modules.bookstore.reports import MONEY, NUMBER, Column, Period, Report, parse_period, today
from appgenesis.modules.supplies.catalog import list_items, list_products, sort_key

BY_PRODUCT, BY_REASON, BY_DEPARTMENT = "produto", "motivo", "departamento"
# De A a Z, como todas as listas de escolha.
GROUPS = {BY_DEPARTMENT: "Departamento", BY_REASON: "Motivo de saída", BY_PRODUCT: "Produto"}
_KINDS = ("entry", "exit", "count")


# ###################################################################################
# (1) STOCK DE HOJE
# ###################################################################################
def _categories(session: Session, entity_id: int) -> dict[int, str]:
    return {item.id: item.name for item in list_items(session, entity_id, "category")}


def below_minimum(session: Session, entity_id: int) -> list[SuppliesProduct]:
    """Os produtos ativos com menos do que o stock minimo."""
    return [row for row in list_products(session, entity_id) if row.is_active and row.stock_quantity < row.min_stock]


def stock_report(session: Session, entity_id: int) -> Report:
    names = _categories(session, entity_id)
    # Um produto inativo tem sempre stock zero.
    rows = [
        (row.name, names[row.category_id], row.min_stock, row.stock_quantity)
        for row in list_products(session, entity_id) if row.is_active
    ]
    return Report(
        columns=[
            Column("name", "Produto"), Column("category", "Categoria"), Column("minimum", "Mínimo", NUMBER),
            Column("stock", "Stock", NUMBER),
        ],
        rows=rows,
        summary=[
            ("Unidades", NUMBER, sum(row[3] for row in rows)), ("Produtos", NUMBER, len(rows)),
            ("Sem stock", NUMBER, sum(row[3] == 0 for row in rows)),
        ],
        notes=["O stock é o de agora."],
    )


def missing_report(session: Session, entity_id: int) -> Report:
    names = _categories(session, entity_id)
    rows = [
        (row.name, names[row.category_id], row.stock_quantity, row.min_stock, row.min_stock - row.stock_quantity)
        for row in below_minimum(session, entity_id)
    ]
    return Report(
        columns=[
            Column("name", "Produto"), Column("category", "Categoria"), Column("stock", "Stock", NUMBER),
            Column("minimum", "Mínimo", NUMBER), Column("missing", "Falta comprar", NUMBER),
        ],
        rows=rows,
        summary=[("Produtos", NUMBER, len(rows)), ("Unidades a comprar", NUMBER, sum(row[4] for row in rows))],
        notes=["Falta comprar = o que falta para chegar ao stock mínimo. Um produto sem mínimo não aparece aqui."],
    )


# ###################################################################################
# (2) MOVIMENTOS DO PERIODO
# ###################################################################################
def movements_report(session: Session, entity_id: int, period: Period, group: str = BY_PRODUCT) -> Report:
    document, movement = SuppliesDocument, SuppliesMovement
    valid = (
        document.entity_id == entity_id, document.voided_at.is_(None),
        document.occurred_on >= period.first, document.occurred_on <= period.last,
    )
    key, names = {
        BY_PRODUCT: (movement.product_id, {row.id: row.name for row in list_products(session, entity_id)}),
        BY_REASON: (document.reason_id, {row.id: row.name for row in list_items(session, entity_id, "exit_reason")}),
        BY_DEPARTMENT: (document.department_id, dict(
            session.execute(select(Department.id, Department.name).where(Department.entity_id == entity_id)).all())),
    }[group]
    totals: dict[int | None, dict[str, int]] = defaultdict(lambda: dict.fromkeys(_KINDS, 0))
    for group_id, kind, quantity in session.execute(
        select(key, document.kind, func.sum(movement.quantity))
        .join(document, document.id == movement.document_id)
        .where(movement.entity_id == entity_id, *valid)
        .group_by(key, document.kind)
    ):
        totals[group_id][kind] += quantity
    count = dict(session.execute(
        select(document.kind, func.count()).where(*valid).group_by(document.kind)).all())
    paid = session.scalar(select(func.sum(document.total)).where(*valid)) or Decimal("0")
    entered, left, adjusted = (sum(row[kind] for row in totals.values()) for kind in _KINDS)
    summary = [
        ("Entraram", NUMBER, entered), ("Saíram", NUMBER, -left), ("Acertos", NUMBER, adjusted),
        ("Registos de entrada", NUMBER, count.get("entry", 0)), ("Registos de saída", NUMBER, count.get("exit", 0)),
        ("Pago em compras", MONEY, paid),
    ]
    notes = ["Conta a data de cada registo. Os registos anulados não contam."]
    if group == BY_PRODUCT:
        rows = [
            (names[group_id], row["entry"], -row["exit"], row["count"], sum(row.values()))
            for group_id, row in totals.items()
        ]
        columns = [
            Column("name", "Produto"), Column("entered", "Entraram", NUMBER), Column("left", "Saíram", NUMBER),
            Column("adjusted", "Acertos", NUMBER), Column("balance", "Diferença", NUMBER),
        ]
        rows.sort(key=lambda row: sort_key(row[0]))
    else:
        # So as saidas tem motivo e departamento.
        rows = [(names[group_id], -row["exit"]) for group_id, row in totals.items() if group_id is not None]
        columns = [Column("name", GROUPS[group]), Column("left", "Saíram", NUMBER)]
        rows.sort(key=lambda row: (-row[1], sort_key(row[0])))
        notes.append("Esta lista tem só as saídas.")
    return Report(columns=columns, rows=rows, summary=summary, notes=notes)


__all__ = [
    "BY_PRODUCT", "GROUPS", "MONEY", "NUMBER", "Period", "Report", "below_minimum", "missing_report",
    "movements_report", "parse_period", "stock_report", "today",
]
