"""Catalogo da Cantina: artigos, menus combinados e listas. docs/specs/cantina-pos-v1.md

Nenhuma funcao faz commit: quem chama decide, para o POS e a importacao poderem juntar passos na mesma transacao.
O stock e o custo medio nunca se gravam aqui; so mudam com um movimento de stock.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.orm import Session

from appgenesis.models import CanteenList, CanteenPackItem, CanteenProduct, CanteenSaleLine, CanteenStockMovement
from appgenesis.models.canteen import LIST_KINDS
from appgenesis.modules.bookstore.catalog import (
    CatalogError, clean_text, delete_inactive, lock_entity, parse_price, proper_name, sort_key,
)

MAX_PACK_ITEMS = 20
MAX_PACK_QUANTITY = 999


@dataclass(frozen=True)
class PackItemInput:
    """Um artigo de um menu, ainda em texto."""

    product_number: int | None
    quantity: str


@dataclass(frozen=True)
class ProductInput:
    """O que vem do formulario, ainda em texto. items so nos menus."""

    title: str = ""
    category_id: str = ""
    brand_id: str = ""
    group_id: str = ""
    size: str = ""
    barcode: str = ""
    price: str = ""
    min_stock: str = ""
    is_active: bool = True
    is_final: bool = True
    items: tuple[PackItemInput, ...] = ()


# ###################################################################################
# (1) VALIDACAO
# ###################################################################################
def _whole(value: str, label: str, lowest: int, highest: int) -> int:
    clean = str(value or "").strip() or "0"
    if not re.fullmatch(r"[0-9]{1,6}", clean) or not lowest <= int(clean) <= highest:
        raise CatalogError(f"{label} tem de ser um número inteiro, de {lowest} a {highest}.")
    return int(clean)


def plain_name(value: str) -> str:
    """«PÃO DE QUEIJO + CAFÉ» fica «Pão de queijo + café»: so a primeira letra maiuscula."""
    return unicodedata.normalize("NFC", value).capitalize()


def suggested_price(cost: Decimal | None, margin: Decimal | None) -> Decimal | None:
    """Custo mais a margem das definicoes, como na folha. None quando falta um dos dois."""
    if not cost or margin is None:
        return None
    return (cost * (100 + margin) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)


# ###################################################################################
# (2) LEITURA
# ###################################################################################
def list_products(session: Session, entity_id: int, packs: bool | None = None) -> list[CanteenProduct]:
    """packs: so os menus, so os artigos, ou tudo."""
    query = select(CanteenProduct).where(CanteenProduct.entity_id == entity_id)
    if packs is not None:
        query = query.where(CanteenProduct.is_pack.is_(packs))
    return sorted(session.scalars(query).all(), key=lambda row: (sort_key(row.title), row.number))


def list_items(session: Session, entity_id: int, kind: str | None = None) -> list[CanteenList]:
    query = select(CanteenList).where(CanteenList.entity_id == entity_id)
    if kind is not None:
        query = query.where(CanteenList.kind == kind)
    return sorted(session.scalars(query).all(), key=lambda row: sort_key(row.name))


def get_product(session: Session, entity_id: int, number: int, pack: bool | None = None) -> CanteenProduct:
    row = session.scalar(
        select(CanteenProduct).where(CanteenProduct.entity_id == entity_id, CanteenProduct.number == number)
    )
    if row is None or (pack is not None and row.is_pack != pack):
        raise CatalogError("Este registo já não existe.")
    return row


def get_item(session: Session, entity_id: int, kind: str, item_id: int) -> CanteenList:
    row = session.scalar(
        select(CanteenList).where(
            CanteenList.entity_id == entity_id, CanteenList.kind == kind, CanteenList.id == item_id
        )
    )
    if row is None:
        raise CatalogError("Este registo já não existe.")
    return row


def pack_contents(
    session: Session, entity_id: int, pack_ids: Iterable[int] | None = None
) -> dict[int, list[tuple[CanteenProduct, int]]]:
    """Por id do menu, os artigos e quantos leva de cada um, de A a Z."""
    query = (
        select(CanteenPackItem.pack_id, CanteenProduct, CanteenPackItem.quantity)
        .join(CanteenProduct, CanteenProduct.id == CanteenPackItem.product_id)
        .where(CanteenPackItem.entity_id == entity_id)
    )
    if pack_ids is not None:
        query = query.where(CanteenPackItem.pack_id.in_(list(pack_ids)))
    found: dict[int, list[tuple[CanteenProduct, int]]] = {}
    for pack_id, product, quantity in session.execute(query):
        found.setdefault(pack_id, []).append((product, quantity))
    return {pack_id: sorted(rows, key=lambda row: sort_key(row[0].title)) for pack_id, rows in found.items()}


def pack_cost(contents: Iterable[tuple[CanteenProduct, int]]) -> Decimal | None:
    """A soma do custo dos artigos. Desconhecido, se faltar o custo de um deles."""
    costs = [None if product.average_cost is None else product.average_cost * quantity for product, quantity in contents]
    return None if not costs or None in costs else sum(costs, Decimal("0"))


# ###################################################################################
# (3) GRAVACAO
# ###################################################################################
def _list_choice(session: Session, entity_id: int, kind: str, value: str, current_id: int | None) -> int | None:
    clean = str(value or "").strip()
    if not clean:
        return None
    row = session.scalar(
        select(CanteenList).where(
            CanteenList.entity_id == entity_id, CanteenList.kind == kind, CanteenList.id == int(clean)
        )
    ) if re.fullmatch(r"[0-9]{1,9}", clean) else None
    # Um valor inativo so se mantem em quem ja o tinha.
    if row is None or not (row.is_active or row.id == current_id):
        raise CatalogError("Escolha a categoria, a marca e o grupo das listas.")
    return row.id


def _refuse_repeated_code(session: Session, entity_id: int, code: str | None, own_id: int | None) -> None:
    if code is None:
        return
    other = session.scalar(
        select(CanteenProduct).where(CanteenProduct.entity_id == entity_id, CanteenProduct.barcode == code))
    if other is not None and other.id != own_id:
        state = "" if other.is_active else " (inativo)"
        raise CatalogError(f"Código de barras já usado em {other.title}{state}, número {other.number}.")


def barcode_locked(session: Session, row: CanteenProduct) -> bool:
    """O codigo identifica o que ja entrou ou saiu: depois do primeiro movimento ou venda, nao muda.

    Anulados contam, porque ficam no historico. So um menu pode nao ter codigo: ainda se pode indicar o primeiro.
    """
    return bool(row.barcode) and bool(session.scalar(select(or_(
        exists().where(CanteenStockMovement.entity_id == row.entity_id, CanteenStockMovement.product_id == row.id),
        # Um menu nao tem stock: a venda fica na linha.
        exists().where(CanteenSaleLine.entity_id == row.entity_id, CanteenSaleLine.product_id == row.id),
    ))))


def _check_items(
    session: Session, entity_id: int, items: Iterable[PackItemInput], is_active: bool
) -> list[tuple[CanteenProduct, int]]:
    """Os artigos de um menu: os que existem, sem repetir e sem outros menus."""
    wanted = list(items)
    if not 1 <= len(wanted) <= MAX_PACK_ITEMS:
        raise CatalogError(f"Um combo leva de 1 a {MAX_PACK_ITEMS} artigos.")
    numbers = [item.product_number for item in wanted]
    if None in numbers:
        raise CatalogError("Escolha os artigos da lista.")
    if len(set(numbers)) != len(numbers):
        raise CatalogError("O mesmo artigo aparece duas vezes no combo. Mude a quantidade.")
    found = {row.number: row for row in session.scalars(select(CanteenProduct).where(
        CanteenProduct.entity_id == entity_id, CanteenProduct.number.in_(numbers), CanteenProduct.is_pack.is_(False),
    ))}
    rows = []
    for item in wanted:
        product = found.get(item.product_number)
        if product is None:
            raise CatalogError("Escolha os artigos da lista.")
        if is_active and not product.is_active:
            raise CatalogError(f"{product.title} está inativo. Ative o artigo ou retire-o do combo.")
        rows.append((product, _whole(item.quantity, f"A quantidade de {product.title}", 1, MAX_PACK_QUANTITY)))
    return rows


def _refuse_used_in_pack(session: Session, row: CanteenProduct) -> None:
    title = session.scalar(
        select(CanteenProduct.title).join(CanteenPackItem, CanteenPackItem.pack_id == CanteenProduct.id)
        .where(CanteenPackItem.product_id == row.id, CanteenProduct.is_active.is_(True)).limit(1)
    )
    if title:
        raise CatalogError(f"Este artigo faz parte do combo {title}. Inative primeiro o combo.")


def save_product(
    session: Session, entity_id: int, data: ProductInput, number: int | None = None, is_pack: bool = False
) -> CanteenProduct:
    """Cria (sem numero) ou altera. Um artigo nunca passa a menu, nem um menu a artigo."""
    title = plain_name(clean_text(data.title, 255, "Nome"))
    if not title:
        raise CatalogError("Indique o nome.")
    barcode = clean_text(data.barcode, 64, "Código de barras").replace(" ", "") or None
    if barcode is None and not is_pack:
        raise CatalogError("Indique o código de barras.")
    size = plain_name(clean_text(data.size, 40, "Peso ou volume")) or None
    is_final = is_pack or data.is_final
    # Uma materia-prima nao se vende: pode nao ter preco.
    price = parse_price(data.price if is_final else data.price.strip() or "0")
    if is_pack and not price:
        raise CatalogError("Indique o preço do combo.")
    min_stock = 0 if is_pack else _whole(data.min_stock, "O stock mínimo", 0, 999999)

    lock_entity(session, entity_id)
    row = get_product(session, entity_id, number, is_pack) if number is not None else None
    category_id = _list_choice(session, entity_id, "category", data.category_id, row.category_id if row else None)
    brand_id = None if is_pack else _list_choice(
        session, entity_id, "brand", data.brand_id, row.brand_id if row else None)
    group_id = None if is_pack else _list_choice(
        session, entity_id, "group", data.group_id, row.group_id if row else None)
    if row is not None and barcode != row.barcode and barcode_locked(session, row):
        raise CatalogError(f"{row.title} já tem movimentos. O código de barras {row.barcode} já não pode mudar.")
    _refuse_repeated_code(session, entity_id, barcode, row.id if row else None)
    items = _check_items(session, entity_id, data.items, data.is_active) if is_pack else []
    if row is not None and not is_pack and row.is_active and not data.is_active:
        _refuse_used_in_pack(session, row)
    if row is None:
        last = session.scalar(select(func.max(CanteenProduct.number)).where(CanteenProduct.entity_id == entity_id))
        row = CanteenProduct(entity_id=entity_id, number=(last or 0) + 1, is_pack=is_pack)
        session.add(row)
    row.title, row.size, row.barcode = title, None if is_pack else size, barcode
    row.price, row.min_stock, row.is_active = price, min_stock, data.is_active
    row.category_id, row.brand_id, row.is_final = category_id, brand_id, is_final
    row.group_id = group_id
    session.flush()
    if is_pack:
        session.execute(delete(CanteenPackItem).where(CanteenPackItem.pack_id == row.id))
        session.add_all([
            CanteenPackItem(entity_id=entity_id, pack_id=row.id, product_id=product.id, quantity=quantity)
            for product, quantity in items
        ])
        session.flush()
    return row


def save_item(
    session: Session, entity_id: int, kind: str, name: str, is_active: bool = True, item_id: int | None = None,
) -> CanteenList:
    """Cria (sem id) ou altera uma categoria, uma marca, um grupo, um fornecedor ou um motivo de oferta."""
    if kind not in LIST_KINDS:
        raise CatalogError("Lista desconhecida.")
    clean = clean_text(name, 160, "Nome")
    if not clean:
        raise CatalogError("Indique o nome.")
    if kind in ("category", "group"):
        clean = plain_name(clean)  # «BEBIDAS» e «bebidas» ficam «Bebidas», venham do ecra ou da folha.
    elif kind == "brand":
        clean = proper_name(clean)
    lock_entity(session, entity_id)
    row = get_item(session, entity_id, kind, item_id) if item_id is not None else None
    for other in list_items(session, entity_id, kind):
        if other.id != item_id and other.name.casefold() == clean.casefold():
            state = "" if other.is_active else " nos inativos"
            raise CatalogError(f"{other.name} já existe{state}.")
    if row is None:
        row = CanteenList(entity_id=entity_id, kind=kind)
        session.add(row)
    row.name, row.is_active = clean, is_active
    session.flush()
    return row


# ###################################################################################
# (4) ELIMINACAO
# ###################################################################################
def delete_product(session: Session, entity_id: int, number: int, is_pack: bool = False) -> str:
    """Devolve a imagem que deixou de ter dono, para apagar depois do commit."""
    lock_entity(session, entity_id)
    row = get_product(session, entity_id, number, is_pack)
    image_path = row.image_path or ""
    delete_inactive(session, row, "Já há compras, vendas, stock ou combos com este registo. Fica nos inativos.")
    return image_path


def delete_item(session: Session, entity_id: int, kind: str, item_id: int) -> None:
    lock_entity(session, entity_id)
    row = get_item(session, entity_id, kind, item_id)
    delete_inactive(session, row, "Há artigos com este valor. Fica nos inativos.")


__all__ = [
    "CatalogError", "PackItemInput", "ProductInput", "barcode_locked", "clean_text", "delete_item", "delete_product", "get_item",
    "get_product", "list_items", "list_products", "lock_entity", "pack_contents", "pack_cost", "parse_price",
    "plain_name", "save_item", "save_product", "sort_key", "suggested_price",
]
