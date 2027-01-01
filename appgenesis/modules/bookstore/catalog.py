"""Catalogo da Livraria: livros, categorias, autores, editoras e fornecedores. docs/specs/livraria-pos-v1.md

Nenhuma funcao faz commit: quem chama decide, para o POS e a importacao poderem juntar passos na mesma transacao.
O stock e o custo medio nunca se gravam aqui; so mudam com um movimento de stock.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreList, BookstoreProduct, BookstoreStockMovement, Entity
from appgenesis.models.bookstore import LIST_KINDS
from appgenesis.modules.bookstore.web_fetch import FetchError, split_url


# Num campo de escolha: um nome que ainda nao esta na lista e entra nela ao Guardar («novo:Ana Exemplo»).
NEW_PREFIX = "novo:"


class CatalogError(ValueError):
    """Dados recusados. A mensagem e para mostrar a pessoa."""


@dataclass(frozen=True)
class ProductInput:
    """O que vem do formulario, ainda em texto."""

    title: str = ""
    category_id: str = ""
    author_id: str = ""
    publisher_id: str = ""
    isbn: str = ""
    barcode: str = ""
    price: str = ""
    min_stock: str = ""
    is_active: bool = True


# ###################################################################################
# (1) LIMPEZA E VALIDACAO
# ###################################################################################
def sort_key(value: Any) -> str:
    """Ordem A-Z sem distinguir maiusculas nem acentos."""
    text = unicodedata.normalize("NFD", str(value or "").casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def clean_text(value: str, limit: int, label: str) -> str:
    clean = " ".join(str(value or "").split())
    if len(clean) > limit:
        raise CatalogError(f"{label}: no máximo {limit} caracteres.")
    return clean


def proper_name(value: str) -> str:
    """«KENNETH E. HAGIN» fica «Kenneth E. Hagin»: maiuscula em cada nome, menos nas particulas do meio."""
    text = unicodedata.normalize("NFC", value)
    return re.sub(
        r"[^\W\d_]+(?:['’][^\W\d_]\b)?",
        lambda match: match[0].lower() if match.start() and re.fullmatch(
            r"\s(?:de|da|do|das|dos|e)\s", text[match.start() - 1:match.end() + 1], re.IGNORECASE,
        ) else match[0].capitalize(),
        text,
    )


def _ean_check_digit(first_twelve: str) -> str:
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(first_twelve))
    return str(-total % 10)


def normalize_isbn(value: str) -> str | None:
    """ISBN com 13 digitos, a partir de 10 ou 13 com ou sem hifenes. Vazio devolve None."""
    code = re.sub(r"[\s\-\u2010-\u2015]", "", str(value or "")).upper()
    if not code:
        return None
    if re.fullmatch(r"[0-9]{9}[0-9X]", code):
        if sum((10 - i) * (10 if char == "X" else int(char)) for i, char in enumerate(code)) % 11 == 0:
            return f"978{code[:9]}{_ean_check_digit('978' + code[:9])}"
    elif re.fullmatch(r"97[89][0-9]{10}", code) and code[12] == _ean_check_digit(code[:12]):
        return code
    raise CatalogError("O ISBN não é válido. Confirme os números na contracapa ou deixe o campo vazio.")


def normalize_website(value: str) -> str | None:
    """So o endereco do site, sempre https. Vazio devolve None."""
    clean = str(value or "").strip()
    if not clean:
        return None
    clean = re.sub(r"^http://", "https://", clean, flags=re.IGNORECASE)
    try:
        host, _ = split_url(clean if "://" in clean else f"https://{clean}")
    except FetchError as error:
        raise CatalogError("O site não é um endereço válido.") from error
    if len(host) > 200:
        raise CatalogError("O site não é um endereço válido.")
    return f"https://{host}"


def is_other_barcode(code: str) -> bool:
    """Codigo de barras EAN-13 que nao e ISBN: as Biblias brasileiras trazem 789."""
    return (
        re.fullmatch(r"[0-9]{13}", code) is not None
        and not code.startswith(("978", "979"))
        and code[12] == _ean_check_digit(code[:12])
    )


def parse_price(value: str, label: str = "o preço") -> Decimal:
    """Aceita 12, 12,5 e 12.50."""
    clean = str(value or "").replace("€", "").strip()
    if not re.fullmatch(r"[0-9]{1,8}([.,][0-9]{1,2})?", clean):
        raise CatalogError(f"Indique {label} em euros, com até duas casas decimais.")
    return Decimal(clean.replace(",", ".")).quantize(Decimal("0.01"))


def _min_stock(value: str) -> int:
    clean = str(value or "").strip() or "0"
    if not re.fullmatch(r"[0-9]{1,6}", clean):
        raise CatalogError("O stock mínimo tem de ser um número inteiro, zero ou maior.")
    return int(clean)


# ###################################################################################
# (2) LEITURA
# ###################################################################################
def list_products(session: Session, entity_id: int) -> list[BookstoreProduct]:
    rows = session.scalars(select(BookstoreProduct).where(BookstoreProduct.entity_id == entity_id)).all()
    return sorted(rows, key=lambda row: (sort_key(row.title), row.number))


def list_items(session: Session, entity_id: int, kind: str | None = None) -> list[BookstoreList]:
    query = select(BookstoreList).where(BookstoreList.entity_id == entity_id)
    if kind is not None:
        query = query.where(BookstoreList.kind == kind)
    return sorted(session.scalars(query).all(), key=lambda row: sort_key(row.name))


def get_product(session: Session, entity_id: int, number: int) -> BookstoreProduct:
    row = session.scalar(
        select(BookstoreProduct).where(BookstoreProduct.entity_id == entity_id, BookstoreProduct.number == number)
    )
    if row is None:
        raise CatalogError("Este livro já não existe.")
    return row


def get_item(session: Session, entity_id: int, kind: str, item_id: int) -> BookstoreList:
    row = session.scalar(
        select(BookstoreList).where(
            BookstoreList.entity_id == entity_id, BookstoreList.kind == kind, BookstoreList.id == item_id
        )
    )
    if row is None:
        raise CatalogError("Este registo já não existe.")
    return row


# ###################################################################################
# (3) GRAVACAO
# ###################################################################################
def lock_entity(session: Session, entity_id: int) -> None:
    """Uma gravacao de cada vez por entidade: numero, ISBN e codigo ficam unicos sem corridas."""
    session.execute(select(Entity.id).where(Entity.id == entity_id).with_for_update(key_share=True)).scalar_one()


def _list_choice(session: Session, entity_id: int, kind: str, value: str, current_id: int | None) -> int | None:
    clean = str(value or "").strip()
    if not clean:
        return None
    row = session.scalar(
        select(BookstoreList).where(
            BookstoreList.entity_id == entity_id, BookstoreList.kind == kind, BookstoreList.id == int(clean)
        )
    ) if re.fullmatch(r"[0-9]{1,9}", clean) else None
    # Um valor inativo so se mantem em quem ja o tinha.
    if row is None or not (row.is_active or row.id == current_id):
        raise CatalogError("Escolha uma categoria, um autor e uma editora das listas.")
    return row.id


def _refuse_repeated_code(session: Session, entity_id: int, code: str | None, own_id: int | None, label: str) -> None:
    """Cada codigo aponta para um so livro, esteja no ISBN ou no codigo de barras: o leitor nao distingue."""
    if code is None:
        return
    query = select(BookstoreProduct).where(
        BookstoreProduct.entity_id == entity_id,
        or_(BookstoreProduct.isbn == code, BookstoreProduct.barcode == code),
    )
    if own_id is not None:
        query = query.where(BookstoreProduct.id != own_id)
    other = session.scalars(query.limit(1)).first()
    if other is not None:
        state = "" if other.is_active else " (inativo)"
        raise CatalogError(f"{label} já usado no livro {other.number}, {other.title}{state}.")


def has_movements(session: Session, row: BookstoreProduct) -> bool:
    """Depois do primeiro movimento, o ISBN e o codigo de barras ja nao mudam: sao eles que conciliam o stock.

    Anulados contam, porque ficam no historico. Um campo vazio ainda se pode preencher.
    """
    return bool(session.scalar(select(exists().where(
        BookstoreStockMovement.entity_id == row.entity_id, BookstoreStockMovement.product_id == row.id))))


def save_product(session: Session, entity_id: int, data: ProductInput, number: int | None = None) -> BookstoreProduct:
    """Cria (sem numero) ou altera o livro com esse numero."""
    title = clean_text(data.title, 255, "Título")
    if not title:
        raise CatalogError("Indique o título.")
    isbn = normalize_isbn(data.isbn)
    barcode = clean_text(data.barcode, 64, "Código de barras").replace(" ", "") or None
    price = parse_price(data.price)
    min_stock = _min_stock(data.min_stock)

    lock_entity(session, entity_id)
    row = get_product(session, entity_id, number) if number is not None else None
    own_id = row.id if row else None
    choices = {
        column: _list_choice(session, entity_id, kind, value, getattr(row, column) if row else None)
        for column, kind, value in (
            ("category_id", "category", data.category_id),
            ("author_id", "author", data.author_id),
            ("publisher_id", "publisher", data.publisher_id),
        )
    }
    if row is not None:
        changed = [
            f"{label} {old}" for label, old, new in (("ISBN", row.isbn, isbn), ("código de barras", row.barcode, barcode))
            if old and old != new
        ]
        if changed and has_movements(session, row):
            raise CatalogError(f"{row.title} já tem movimentos. O {' e o '.join(changed)} já não pode mudar.")
    _refuse_repeated_code(session, entity_id, isbn, own_id, "ISBN")
    _refuse_repeated_code(session, entity_id, barcode, own_id, "Código de barras")
    if row is None:
        last = session.scalar(
            select(func.max(BookstoreProduct.number)).where(BookstoreProduct.entity_id == entity_id)
        )
        row = BookstoreProduct(entity_id=entity_id, number=(last or 0) + 1)
        session.add(row)
    row.title, row.isbn, row.barcode = title, isbn, barcode
    row.price, row.min_stock, row.is_active = price, min_stock, data.is_active
    for column, value in choices.items():
        setattr(row, column, value)
    session.flush()
    return row


def save_item(
    session: Session, entity_id: int, kind: str, name: str, is_active: bool = True, item_id: int | None = None,
    website: str = "",
) -> BookstoreList:
    """Cria (sem id) ou altera uma categoria, um autor, uma editora ou um fornecedor. So o fornecedor tem site."""
    if kind not in LIST_KINDS:
        raise CatalogError("Lista desconhecida.")
    clean = clean_text(name, 160, "Nome")
    if not clean:
        raise CatalogError("Indique o nome.")
    if kind == "category":
        clean = clean.capitalize()  # «BÍBLIA» e «bíblia» ficam «Bíblia», venham do ecra ou da folha.
    elif kind in ("author", "publisher"):
        clean = proper_name(clean)
    site = normalize_website(website) if kind == "supplier" else None
    lock_entity(session, entity_id)
    row = get_item(session, entity_id, kind, item_id) if item_id is not None else None
    for other in list_items(session, entity_id, kind):
        if other.id != item_id and other.name.casefold() == clean.casefold():
            state = "" if other.is_active else " nos inativos"
            raise CatalogError(f"{other.name} já existe{state}.")
    if row is None:
        row = BookstoreList(entity_id=entity_id, kind=kind)
        session.add(row)
    row.name, row.is_active, row.website = clean, is_active, site
    session.flush()
    return row


def item_id_for(session: Session, entity_id: int, kind: str, value: str) -> str:
    """Troca «novo:Nome» pelo id do registo com esse nome, criado agora se for preciso. O resto fica igual."""
    if not value.startswith(NEW_PREFIX):
        return value
    name = value[len(NEW_PREFIX):]
    lock_entity(session, entity_id)
    row = next(
        (item for item in list_items(session, entity_id, kind) if item.is_active and sort_key(item.name) == sort_key(name)),
        None,
    )
    return str((row or save_item(session, entity_id, kind, name)).id)


# ###################################################################################
# (4) ELIMINACAO
# ###################################################################################
def delete_inactive(session: Session, row: Any, in_use: str) -> None:
    if row.is_active:
        raise CatalogError("Só se elimina um registo inativo.")
    try:
        with session.begin_nested():
            session.delete(row)
            session.flush()
    except IntegrityError as error:
        raise CatalogError(in_use) from error


def delete_product(session: Session, entity_id: int, number: int) -> str:
    """Devolve a capa que deixou de ter dono, para apagar depois do commit."""
    lock_entity(session, entity_id)
    row = get_product(session, entity_id, number)
    cover_path = row.cover_path or ""
    delete_inactive(session, row, "Este livro já tem compras, vendas ou stock. Fica nos inativos.")
    return cover_path


def delete_item(session: Session, entity_id: int, kind: str, item_id: int) -> None:
    lock_entity(session, entity_id)
    row = get_item(session, entity_id, kind, item_id)
    delete_inactive(session, row, "Há livros ou campanhas com este valor. Fica nos inativos.")


__all__ = [
    "NEW_PREFIX", "CatalogError", "ProductInput", "clean_text", "delete_inactive", "delete_item", "delete_product", "get_item", "get_product", "has_movements", "is_other_barcode", "item_id_for",
    "list_items", "list_products", "lock_entity", "normalize_isbn", "normalize_website", "parse_price", "proper_name", "save_item", "save_product", "sort_key",
]
