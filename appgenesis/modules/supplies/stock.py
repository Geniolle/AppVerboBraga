"""Entradas, saidas, inventario e anulacao do modulo Mercadorias. docs/specs/mercadorias-v1.md

So este ficheiro escreve stock_quantity, sempre com um movimento na mesma transacao. O stock nunca fica negativo.
Nenhuma funcao faz commit. Ordem dos bloqueios, igual para todos: entidade e depois produtos, por id.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import Department, SuppliesDocument, SuppliesMovement, SuppliesProduct
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity, parse_price
from appgenesis.modules.bookstore.purchases import today
from appgenesis.modules.bookstore.stock import Actor, CountInput, parse_quantity, parse_reason
from appgenesis.modules.supplies.catalog import choose_item, sort_key

MAX_LINES = 100
MAX_NOTES = 2000


@dataclass(frozen=True)
class LineInput:
    """Uma linha do formulario, ainda em texto. expires_on so nas entradas."""

    product_number: int | None
    quantity: str
    expires_on: str = ""


@dataclass(frozen=True)
class EntryInput:
    origin: str = ""
    occurred_on: str = ""
    supplier: str = ""
    total: str = ""
    notes: str = ""


@dataclass(frozen=True)
class ExitInput:
    reason_id: str = ""
    department_id: str = ""
    occurred_on: str = ""
    notes: str = ""


# ###################################################################################
# (1) VALIDACAO
# ###################################################################################
def _day(value: str, label: str) -> date:
    try:
        day = date.fromisoformat(str(value or "").strip())
    except ValueError:
        raise CatalogError(f"Indique {label}.") from None
    if not 2000 <= day.year <= 2100:
        raise CatalogError(f"Confirme {label}.")
    return day


def _occurred_on(value: str) -> date:
    day = _day(value, "a data")
    if day > today():
        raise CatalogError("A data não pode ser no futuro.")
    return day


def _notes(value: str) -> str | None:
    clean = str(value or "").strip()
    if len(clean) > MAX_NOTES:
        raise CatalogError(f"Notas: no máximo {MAX_NOTES} caracteres.")
    return clean or None


def list_departments(session: Session, entity_id: int) -> list[Department]:
    rows = session.scalars(select(Department).where(
        Department.entity_id == entity_id, Department.is_active.is_(True))).all()
    return sorted(rows, key=lambda row: sort_key(row.name))


def _department(session: Session, entity_id: int, value: str) -> int:
    clean = str(value or "").strip()
    found = session.scalar(select(Department.id).where(
        Department.entity_id == entity_id, Department.is_active.is_(True), Department.id == int(clean),
    )) if re.fullmatch(r"[0-9]{1,9}", clean) else None
    if found is None:
        raise CatalogError("Escolha o departamento.")
    return found


def _check_lines(lines: list[LineInput]) -> None:
    if not lines:
        raise CatalogError("Junte pelo menos um produto.")
    if len(lines) > MAX_LINES:
        raise CatalogError(f"No máximo {MAX_LINES} linhas de cada vez.")
    if any(line.product_number is None for line in lines):
        raise CatalogError("Escolha os produtos da lista.")


# ###################################################################################
# (2) DOCUMENTOS E MOVIMENTOS
# ###################################################################################
def _lock_products(session: Session, entity_id: int, numbers: Iterable[int | None]) -> dict[int, SuppliesProduct]:
    """Bloqueia os produtos, com o stock acabado de ler. A entidade ja tem de estar bloqueada."""
    wanted = set(numbers)
    rows = session.scalars(
        select(SuppliesProduct)
        .where(SuppliesProduct.entity_id == entity_id, SuppliesProduct.number.in_(wanted - {None}))
        .order_by(SuppliesProduct.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(rows) != len(wanted):
        raise CatalogError("Escolha os produtos da lista.")
    return {row.number: row for row in rows}


def _repeated(session: Session, entity_id: int, request_key: str) -> SuppliesDocument | None:
    """Bloqueia a entidade e diz se este pedido ja foi gravado: dois toques em Guardar gravam uma vez."""
    if not re.fullmatch(r"[0-9a-f]{32}", request_key):
        raise CatalogError("O formulário chegou incompleto. Volte a abrir o ecrã.")
    lock_entity(session, entity_id)
    return session.scalar(select(SuppliesDocument).where(
        SuppliesDocument.entity_id == entity_id, SuppliesDocument.request_key == request_key))


def _add_document(session: Session, entity_id: int, kind: str, request_key: str, actor: Actor, **values: Any):
    last = session.scalar(select(func.max(SuppliesDocument.number)).where(SuppliesDocument.entity_id == entity_id))
    document = SuppliesDocument(
        entity_id=entity_id, number=(last or 0) + 1, kind=kind, request_key=request_key,
        created_by_user_id=actor.user_id, created_by_name=actor.name, **values,
    )
    session.add(document)
    session.flush()
    return document


def _add_movement(
    session: Session, document: SuppliesDocument, product: SuppliesProduct, line_number: int, kind: str, quantity: int,
    expires_on: date | None = None,
) -> None:
    session.add(SuppliesMovement(
        entity_id=document.entity_id, document_id=document.id, line_number=line_number, product_id=product.id,
        kind=kind, quantity=quantity, expires_on=expires_on,
    ))
    product.stock_quantity += quantity
    session.flush()


# ###################################################################################
# (3) REGISTAR
# ###################################################################################
def _quantity(position: int, product: SuppliesProduct, line: LineInput) -> int:
    try:
        if not product.is_active:
            raise CatalogError("o produto está inativo.")
        return parse_quantity(line.quantity)
    except CatalogError as error:
        raise CatalogError(f"Linha {position}, {product.name}: {error}") from error


def register_entry(
    session: Session, entity_id: int, request_key: str, data: EntryInput, lines: list[LineInput], actor: Actor
) -> SuppliesDocument:
    """Uma compra ou uma doacao. O mesmo produto pode vir em duas linhas, com validades diferentes."""
    done = _repeated(session, entity_id, request_key)
    if done is not None:
        return done
    if data.origin not in ("purchase", "donation"):
        raise CatalogError("Escolha se foi compra ou doação.")
    _check_lines(lines)
    if data.origin == "donation" and (data.total.strip() or data.supplier.strip()):
        raise CatalogError("Uma doação não tem fornecedor nem valor pago.")
    values = {
        "origin": data.origin, "occurred_on": _occurred_on(data.occurred_on),
        "supplier_name": clean_text(data.supplier, 160, "Fornecedor") or None,
        "total": parse_price(data.total, "o valor pago") if data.total.strip() else None, "notes": _notes(data.notes),
    }
    products = _lock_products(session, entity_id, [line.product_number for line in lines])
    document = _add_document(session, entity_id, "entry", request_key, actor, **values)
    for position, line in enumerate(lines, start=1):
        product = products[line.product_number]
        expires_on = _day(line.expires_on, f"a validade de {product.name}") if line.expires_on.strip() else None
        _add_movement(
            session, document, product, position, "entry", _quantity(position, product, line), expires_on)
    return document


def register_exit(
    session: Session, entity_id: int, request_key: str, data: ExitInput, lines: list[LineInput], actor: Actor
) -> SuppliesDocument:
    """Ou saem todos os produtos, ou nao sai nenhum."""
    done = _repeated(session, entity_id, request_key)
    if done is not None:
        return done
    _check_lines(lines)
    values = {
        "occurred_on": _occurred_on(data.occurred_on),
        "reason_id": choose_item(session, entity_id, "exit_reason", data.reason_id, "Escolha o motivo."),
        "department_id": _department(session, entity_id, data.department_id), "notes": _notes(data.notes),
    }
    if len({line.product_number for line in lines}) != len(lines):
        raise CatalogError("O mesmo produto aparece duas vezes. Junte as quantidades numa só linha.")
    products = _lock_products(session, entity_id, [line.product_number for line in lines])
    wanted = [
        (products[line.product_number], _quantity(position, products[line.product_number], line))
        for position, line in enumerate(lines, start=1)
    ]
    missing = [
        f"{product.name} (há {product.stock_quantity}, pediu {quantity})"
        for product, quantity in wanted if quantity > product.stock_quantity
    ]
    if missing:
        raise CatalogError(f"Não há stock suficiente: {', '.join(missing)}. Nada saiu.")
    document = _add_document(session, entity_id, "exit", request_key, actor, **values)
    for position, (product, quantity) in enumerate(wanted, start=1):
        _add_movement(session, document, product, position, "exit", -quantity)
    return document


def register_count(
    session: Session, entity_id: int, request_key: str, counts: list[CountInput], reason: str, actor: Actor
) -> int:
    """Acerta o stock pela contagem. Devolve quantos produtos mudaram. Linhas por preencher nao contam."""
    done = _repeated(session, entity_id, request_key)
    if done is not None:
        return session.scalar(select(func.count()).select_from(SuppliesMovement).where(
            SuppliesMovement.document_id == done.id, SuppliesMovement.kind == "count"))
    filled = [count for count in counts if count.counted.strip()]
    if not filled:
        raise CatalogError("Escreva a quantidade contada de pelo menos um produto.")
    if len({count.product_number for count in filled}) != len(filled):
        raise CatalogError("O mesmo produto aparece duas vezes na contagem.")
    products = _lock_products(session, entity_id, [count.product_number for count in filled])
    # Antes de qualquer outro erro: a pagina volta com o stock novo e estes produtos tem de ser contados outra vez.
    moved = [
        f"{product.name} (agora {product.stock_quantity})"
        for count in filled
        if count.seen.strip() != str((product := products[count.product_number]).stock_quantity)
    ]
    if moved:
        raise CatalogError(f"O stock mudou entretanto. Conte outra vez: {', '.join(moved)}.")
    why = parse_reason(reason)
    changes = []
    for count in filled:
        product = products[count.product_number]
        difference = parse_quantity(count.counted, minimum=0) - product.stock_quantity
        if difference > 0 and not product.is_active:
            raise CatalogError(f"{product.name} está inativo. Ative o produto antes de lhe dar stock.")
        if difference:
            changes.append((product, difference))
    if changes:
        document = _add_document(session, entity_id, "count", request_key, actor, occurred_on=today(), notes=why)
        for position, (product, difference) in enumerate(changes, start=1):
            _add_movement(session, document, product, position, "count", difference)
    return len(changes)


# ###################################################################################
# (4) ANULAR
# ###################################################################################
def void_document(
    session: Session, entity_id: int, kind: str, number: int, reason: str, actor: Actor
) -> SuppliesDocument:
    """Repoe o stock. O registo fica no historico, com autor e motivo."""
    why = parse_reason(reason)
    lock_entity(session, entity_id)
    document = get_document(session, entity_id, kind, number)
    session.refresh(document)
    if document.voided_at is not None:
        raise CatalogError("Este registo já está anulado.")
    lines = list_lines(session, document)
    products = _lock_products(session, entity_id, [product.number for _, product in lines])
    back: Counter[int] = Counter()
    for movement, product in lines:
        back[product.number] -= movement.quantity
    for product_number, quantity in back.items():
        product = products[product_number]
        after = product.stock_quantity + quantity
        if after < 0:
            raise CatalogError(
                f"Não é possível anular: {product.name} ficava com stock negativo ({product.stock_quantity} em stock, "
                f"{-quantity} a retirar).")
        if after and not product.is_active:
            raise CatalogError(f"{product.name} está inativo. Ative o produto antes de anular.")
    document.voided_at, document.void_reason = datetime.now(timezone.utc), why
    document.voided_by_user_id, document.voided_by_name = actor.user_id, actor.name
    for movement, product in lines:
        _add_movement(
            session, document, products[product.number], movement.line_number, "void", -movement.quantity)
    return document


# ###################################################################################
# (5) LEITURA
# ###################################################################################
def get_document(session: Session, entity_id: int, kind: str, number: int) -> SuppliesDocument:
    row = session.scalar(select(SuppliesDocument).where(
        SuppliesDocument.entity_id == entity_id, SuppliesDocument.kind == kind, SuppliesDocument.number == number))
    if row is None:
        raise CatalogError("Este registo não existe.")
    return row


def list_documents(session: Session, entity_id: int, kind: str, voided: bool, limit: int) -> list[SuppliesDocument]:
    """Os mais recentes primeiro."""
    marked = SuppliesDocument.voided_at.is_not(None) if voided else SuppliesDocument.voided_at.is_(None)
    return list(session.scalars(
        select(SuppliesDocument)
        .where(SuppliesDocument.entity_id == entity_id, SuppliesDocument.kind == kind, marked)
        .order_by(SuppliesDocument.occurred_on.desc(), SuppliesDocument.number.desc())
        .limit(limit)
    ))


def lines_by_document(
    session: Session, entity_id: int, document_ids: list[int]
) -> dict[int, list[tuple[SuppliesMovement, SuppliesProduct]]]:
    """As linhas de cada documento, sem as que o anularam."""
    found: dict[int, list[tuple[SuppliesMovement, SuppliesProduct]]] = {key: [] for key in document_ids}
    if document_ids:
        for movement, product in session.execute(
            select(SuppliesMovement, SuppliesProduct)
            .join(SuppliesProduct, SuppliesProduct.id == SuppliesMovement.product_id)
            .where(
                SuppliesMovement.entity_id == entity_id, SuppliesMovement.document_id.in_(document_ids),
                SuppliesMovement.kind != "void")
            .order_by(SuppliesMovement.document_id, SuppliesMovement.line_number)
        ):
            found[movement.document_id].append((movement, product))
    return found


def list_lines(session: Session, document: SuppliesDocument) -> list[tuple[SuppliesMovement, SuppliesProduct]]:
    return lines_by_document(session, document.entity_id, [document.id])[document.id]


def list_movements(
    session: Session, entity_id: int, limit: int, product_number: int | None = None
) -> list[tuple[SuppliesMovement, SuppliesProduct, SuppliesDocument]]:
    """Os mais recentes primeiro."""
    query = (
        select(SuppliesMovement, SuppliesProduct, SuppliesDocument)
        .join(SuppliesProduct, SuppliesProduct.id == SuppliesMovement.product_id)
        .join(SuppliesDocument, SuppliesDocument.id == SuppliesMovement.document_id)
        .where(SuppliesMovement.entity_id == entity_id)
    )
    if product_number is not None:
        query = query.where(SuppliesProduct.number == product_number)
    return [tuple(row) for row in session.execute(query.order_by(SuppliesMovement.id.desc()).limit(limit))]


def stock_differences(session: Session, entity_id: int) -> list[tuple[str, int, int]]:
    """Produtos em que o stock nao e a soma dos movimentos: (nome, stock, soma). Deve estar sempre vazio."""
    total = func.coalesce(func.sum(SuppliesMovement.quantity), 0)
    return [
        tuple(row) for row in session.execute(
            select(SuppliesProduct.name, SuppliesProduct.stock_quantity, total)
            .outerjoin(SuppliesMovement, SuppliesMovement.product_id == SuppliesProduct.id)
            .where(SuppliesProduct.entity_id == entity_id)
            .group_by(SuppliesProduct.id)
            .having(SuppliesProduct.stock_quantity != total)
            .order_by(SuppliesProduct.name)
        )
    ]


__all__ = [
    "MAX_LINES", "MAX_NOTES", "Actor", "CountInput", "EntryInput", "ExitInput", "LineInput", "get_document",
    "lines_by_document", "list_departments", "list_documents", "list_lines", "list_movements", "register_count",
    "register_entry", "register_exit", "stock_differences", "today", "void_document",
]
