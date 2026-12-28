"""Importacao da folha AppVerboShop: livros, listas e compras antigas. docs/specs/livraria-pos-v1.md, secao 7

A simulacao e a propria importacao, desfeita no fim por quem chama: o relatorio nunca promete o que a gravacao recusa.
Nenhuma funcao faz commit. Um livro ou uma compra que ja exista nunca muda.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreList, BookstoreProduct, BookstorePurchase, BookstorePurchaseLine
from appgenesis.modules.bookstore.catalog import (
    CatalogError, ProductInput, clean_text, is_other_barcode, list_items, list_products, lock_entity, normalize_isbn, parse_price,
    save_item, save_product, sort_key,
)
from appgenesis.modules.bookstore.purchases import (
    MAX_LINES, HeaderInput, LineInput, parse_discount, register_purchase, today,
)
from appgenesis.modules.bookstore.stock import Actor, parse_quantity, round_cost
from appgenesis.modules.bookstore.workbook import SheetRow, parse_day, parse_money, parse_percent, read_workbook

TITLES, PURCHASES, SALES = "TITULOS", "DB_COMPRAS", "DB_VENDAS"
_BOOK_COLUMNS = ("TITULOS", "ISBN", "ARTIGO", "EDITORA", "AUTOR")
SHEETS = {
    TITLES: (*_BOOK_COLUMNS, "CAPA DO LIVRO"),
    PURCHASES: ("ID_TABLE", "DATA DA COMPRA", *_BOOK_COLUMNS, "VALOR CAPA", "DESCONTO", "QUANTIDADE", "STATUS"),
    SALES: ("DATA DA VENDA", "TÍTULO 1", "PREÇO DE CAPA 1", "ISBN1", "FORMA DE PAGAMENTO", "TOTAL A PAGAR"),
}
SALE_BLOCKS = range(1, 6)
DONE_STATUS = "concluido"
MAX_KEY = 40
# De onde vem o preco, do menos para o mais certo.
FROM_BLOCKED_PURCHASE, FROM_SALE, FROM_PURCHASE = range(3)
IMPORT_NOTE = "Importada da folha AppVerboShop."


@dataclass(frozen=True)
class Note:
    """Um problema, com o sitio da folha onde se corrige."""

    sheet: str
    row: int
    item: str
    message: str


@dataclass
class Book:
    """Um livro da folha, juntando as linhas que falam dele."""

    title: str
    code: str | None  # ISBN ou outro codigo de barras
    category: str
    author: str
    publisher: str
    row: SheetRow
    cover: str = ""
    price: Decimal | None = None
    price_from: tuple[int, date, int] | None = None
    blocked: bool = False
    is_new: bool = False
    product: BookstoreProduct | None = None

    def offer_price(self, price: Decimal, source: int, day: date | None, row: int) -> None:
        """Vale a compra certa mais recente; sem ela, a ultima venda; sem venda, uma compra por corrigir."""
        origin = (source, day or date.min, row)
        if self.price_from is None or origin > self.price_from:
            self.price, self.price_from = price, origin


@dataclass
class Report:
    blocked: list[Note] = field(default_factory=list)
    warnings: list[Note] = field(default_factory=list)
    books: list[Book] = field(default_factory=list)
    purchases: list[tuple[BookstorePurchase, int, Decimal]] = field(default_factory=list)
    credits: list[tuple[SheetRow, date | None, bool]] = field(default_factory=list)
    known_lines: int = 0
    fingerprint: str = ""

    @property
    def new_books(self) -> list[Book]:
        return [book for book in self.books if book.is_new]

    def block(self, row: SheetRow, item: str, message: str) -> None:
        self.blocked.append(Note(row.sheet, row.number, item, message))

    def warn(self, row: SheetRow, item: str, message: str) -> None:
        self.warnings.append(Note(row.sheet, row.number, item, message))


def _past(day: date | None) -> date | None:
    """Uma data que nao pode ser verdade nao decide nada."""
    return day if day and 2000 <= day.year and day <= today() else None


def title_key(value: str) -> str:
    """O mesmo titulo com outra pontuacao, acentos ou espacos e o mesmo livro."""
    return " ".join(re.findall(r"\w+", sort_key(value))) or sort_key(value).strip()


def code_label(code: str) -> str:
    return "código de barras" if is_other_barcode(code) else "ISBN"


def cover_key(path: str) -> str:
    """Nome do ficheiro sem pasta nem extensao. import_v1.js faz a mesma conta as imagens escolhidas."""
    return " ".join(re.findall(r"[a-z0-9]+", sort_key(PurePosixPath(path.replace("\\", "/")).stem)))


# ###################################################################################
# (1) LIVROS DA FOLHA
# ###################################################################################
class _Shelf:
    """Os livros da folha, procurados por codigo (ISBN ou codigo de barras) e por titulo."""

    def __init__(self, report: Report) -> None:
        self.report = report
        self.books: list[Book] = []
        self.by_code: dict[str, Book] = {}
        self.by_title: dict[str, list[Book]] = defaultdict(list)

    def code(self, row: SheetRow, title: str, column: str = "ISBN", quiet: bool = False) -> str | None:
        """A coluna ISBN da folha tambem traz o codigo de barras de artigos sem ISBN."""
        raw = row.get(column)
        if is_other_barcode(raw):
            return raw
        try:
            return normalize_isbn(raw)
        except CatalogError:
            if not quiet:
                self.report.warn(row, title, f"ISBN inválido: {raw}. O livro entra sem ISBN.")
            return None

    def add(self, row: SheetRow, title: str, code: str | None) -> Book:
        book = Book(
            title, code, row.get("ARTIGO"), row.get("AUTOR"), row.get("EDITORA"), row, cover_key(row.get("CAPA DO LIVRO")))
        self.books.append(book)
        self.by_title[title_key(title)].append(book)
        if code:
            self.by_code[code] = book
        return book

    def read_titles(self, rows: list[SheetRow]) -> None:
        for row in rows:
            title = row.get("TITULOS")
            if not title:
                if any(row.get(column) for column in ("ISBN", "AUTOR", "CAPA DO LIVRO")):
                    self.report.block(row, "-", "Falta o título.")
                continue
            code = self.code(row, title)
            same_code = self.by_code.get(code) if code else None
            same_title = self.by_title.get(title_key(title), [])
            if same_code and title_key(same_code.title) != title_key(title):
                message = f"O {code_label(code)} {{}} também está na linha {{}}, noutro título. Nenhum dos dois entra."
                if not same_code.blocked:
                    self.report.block(same_code.row, same_code.title, message.format(code, row.number))
                self.report.block(row, title, message.format(code, same_code.row.number))
                same_code.blocked = True
                # Fica conhecido so pelo titulo, para as compras dele tambem serem recusadas.
                self.add(row, title, None).blocked = True
            elif same_code or (same_title and (code is None or any(book.code is None for book in same_title))):
                known = same_code or next((book for book in same_title if book.code is None), same_title[0])
                self.report.warn(row, title, f"Repete a linha {known.row.number}. Entra um só livro.")
                known.cover = known.cover or cover_key(row.get("CAPA DO LIVRO"))
                if code and known.code is None:
                    known.code = code
                    self.by_code[code] = known
            else:
                if same_title:
                    self.report.warn(
                        row, title, f"O mesmo título está na linha {same_title[0].row.number} com outro código. Entram os dois.")
                self.add(row, title, code)

    def find(self, code: str | None, title: str) -> Book | None:
        """CatalogError quando ha mais de uma hipotese."""
        if code and code in self.by_code:
            return self.by_code[code]
        same = self.by_title.get(title_key(title), []) if title else []
        if code:
            without = [book for book in same if book.code is None]
            if same and not without:
                raise CatalogError(f"O {code_label(code)} {code} não é o deste título no separador {TITLES}.")
            same = without
        if len(same) > 1:
            raise CatalogError("Há mais de um livro com este título. Confirme o código.")
        return same[0] if same else None


# ###################################################################################
# (2) COMPRAS E VENDAS DA FOLHA
# ###################################################################################
@dataclass(frozen=True)
class _KnownLine:
    """Uma linha de compra que ja veio da folha."""

    purchase_number: int
    product_id: int
    quantity: int


@dataclass(frozen=True)
class _Line:
    row: SheetRow
    book: Book
    day: date
    supplier: str
    data: LineInput


def _purchase_line(row: SheetRow, book: Book, day: date | None, cover_price: Decimal | None, report: Report) -> _Line:
    """A linha pronta a registar, ou CatalogError com o que falta."""
    key = row.get("ID_TABLE")
    if not key or len(key) > MAX_KEY:
        raise CatalogError("Falta o ID_TABLE, ou é demasiado longo.")
    status = row.get("STATUS")
    if sort_key(status) != DONE_STATUS:
        raise CatalogError(f"A compra não está concluída (STATUS: {status or 'vazio'}).")
    if book.blocked:
        raise CatalogError("O livro desta compra não entra. Corrija-o primeiro.")
    if day is None:
        raise CatalogError(f"Data da compra inválida: {row.get('DATA DA COMPRA') or 'vazia'}.")
    if cover_price is None:
        raise CatalogError(f"Valor de capa inválido: {row.get('VALOR CAPA') or 'vazio'}.")
    quantity = row.get("QUANTIDADE")
    parse_quantity(quantity)
    percent = parse_percent(row.get("DESCONTO"))
    discount = parse_discount(percent)
    supplier = row.get("EDITORA") or book.publisher
    if not supplier:
        raise CatalogError("Falta a editora, que fica como fornecedor da compra.")
    # O que a gravacao recusaria sem dizer a linha da folha.
    clean_text(supplier, 160, "Editora")
    parse_price(f"{cover_price:.2f}", "o valor de capa")
    cost, written = round_cost(cover_price * (100 - discount) / 100), parse_money(row.get("VALOR UNITÁRIO"))
    if written is not None and abs(written - cost) > Decimal("0.01"):
        paid, worked_out = (f"{value:.2f} €".replace(".", ",") for value in (written, cost))
        report.warn(
            row, book.title, f"O valor unitário é {paid}, mas a capa menos o desconto dá {worked_out}. Entra {worked_out}.")
    return _Line(row, book, day, supplier, LineInput(None, quantity, f"{cover_price:.2f}", percent, key))


def _read_purchases(
    shelf: _Shelf, rows: list[SheetRow], known: dict[str, _KnownLine],
) -> tuple[list[_Line], list[tuple[SheetRow, Book]]]:
    """As linhas novas prontas a registar e as que ja foram importadas, com o livro que a folha lhes da agora."""
    report, lines, old_lines = shelf.report, [], []
    repeated = {key for key, times in Counter(row.get("ID_TABLE") for row in rows).items() if key and times > 1}
    for row in rows:
        title = row.get("TITULOS")
        if not title and not row.get("ISBN"):
            if row.get("QUANTIDADE") or row.get("VALOR CAPA"):
                report.block(row, "-", "Falta o título.")
            continue
        imported = row.get("ID_TABLE") in known
        report.known_lines += imported
        try:
            code = shelf.code(row, title, quiet=True)
            book = shelf.find(code, title)
            if book is None:
                if not title:
                    raise CatalogError("Falta o título.")
                code = shelf.code(row, title)
                book = shelf.add(row, title, code)
                report.warn(row, title, f"O livro não está no separador {TITLES}. Entra com os dados da compra.")
            day, price = _past(parse_day(row.get("DATA DA COMPRA"))), parse_money(row.get("VALOR CAPA"))
            if price is not None:
                right = day is not None and sort_key(row.get("STATUS")) == DONE_STATUS
                book.offer_price(price, FROM_PURCHASE if right else FROM_BLOCKED_PURCHASE, day, row.number)
            if imported:
                old_lines.append((row, book))
                continue
            if row.get("ID_TABLE") in repeated:
                raise CatalogError(f"O ID_TABLE {row.get('ID_TABLE')} está em mais de uma linha.")
            lines.append(_purchase_line(row, book, day, price, report))
            if title and title_key(title) != title_key(book.title):
                report.warn(row, title, f"O código é do livro «{book.title}». A compra entra nesse livro.")
        except CatalogError as error:
            if not imported:
                report.block(row, title or row.get("ISBN"), str(error))
    return lines, old_lines


def _read_sales(shelf: _Shelf, rows: list[SheetRow]) -> None:
    """Das vendas antigas so se tira o preco de livros sem compra e a lista das vendas a credito."""
    for row in rows:
        day = _past(parse_day(row.get("DATA DA VENDA")))
        for block in SALE_BLOCKS:
            price = parse_money(row.get(f"PREÇO DE CAPA {block}"))
            title = row.get(f"TÍTULO {block}")
            if price is None:
                continue
            try:
                book = shelf.find(shelf.code(row, title, f"ISBN{block}", quiet=True), title)
            except CatalogError:
                continue
            if book is not None:
                book.offer_price(price, FROM_SALE, day, row.number)
        if sort_key(row.get("FORMA DE PAGAMENTO")).startswith("credit"):
            shelf.report.credits.append((row, day, row.get("PAGAMENTO VALIDADO") == "TRUE"))


# ###################################################################################
# (3) GRAVAR
# ###################################################################################
class _Catalog:
    """O que ja existe no Genesis, para nao repetir nem alterar."""

    def __init__(self, session: Session, entity_id: int) -> None:
        self.session, self.entity_id = session, entity_id
        self.by_code: dict[str, BookstoreProduct] = {}
        self.by_title: dict[str, list[BookstoreProduct]] = defaultdict(list)
        for product in list_products(session, entity_id):
            self.by_title[title_key(product.title)].append(product)
            for code in (product.isbn, product.barcode):
                if code:
                    self.by_code[code] = product
        self.items: dict[tuple[str, str], BookstoreList] = {
            (item.kind, title_key(item.name)): item for item in list_items(session, entity_id)
        }

    def find(self, book: Book, report: Report) -> BookstoreProduct | None:
        if book.code and book.code in self.by_code:
            return self.by_code[book.code]
        same = self.by_title.get(title_key(book.title), [])
        if book.code:
            column = "barcode" if is_other_barcode(book.code) else "isbn"
            same = [product for product in same if getattr(product, column) is None]
        if len(same) > 1:
            raise CatalogError("Há mais de um livro com este título no Catálogo do Gênesis.")
        if same and book.code:
            report.warn(
                book.row, book.title,
                f"Já está no Catálogo sem {code_label(book.code)} (livro {same[0].number}). "
                f"Acrescente lá o {code_label(book.code)} {book.code}.")
        return same[0] if same else None

    def item_id(self, kind: str, name: str, book: Book, report: Report) -> str:
        if not title_key(name):
            return ""
        key = (kind, title_key(name))
        if key not in self.items:
            self.items[key] = save_item(self.session, self.entity_id, kind, name)
        item = self.items[key]
        if not item.is_active:
            report.warn(book.row, book.title, f"{item.name} está inativo no Catálogo. O livro entra sem esse valor.")
            return ""
        return str(item.id)

    def save(self, book: Book, report: Report) -> None:
        book.product = self.find(book, report)
        if book.product is not None:
            return
        code = book.code or ""
        isbn, barcode = ("", code) if is_other_barcode(code) else (code, "")
        book.product = save_product(
            self.session, self.entity_id,
            ProductInput(
                title=book.title, isbn=isbn, barcode=barcode, price=f"{book.price or 0:.2f}", is_active=book.price is not None,
                category_id=self.item_id("category", book.category, book, report),
                author_id=self.item_id("author", book.author, book, report),
                publisher_id=self.item_id("publisher", book.publisher, book, report),
            ),
        )
        book.is_new = True
        if book.price is None:
            report.warn(book.row, book.title, "Sem preço nas compras nem nas vendas. Entra inativo: indique o preço no Catálogo.")


def _save_purchases(session: Session, entity_id: int, lines: list[_Line], actor: Actor, report: Report) -> None:
    """Uma compra por data e fornecedor, da mais antiga para a mais recente: o custo medio segue essa ordem."""
    groups: dict[tuple[date, str], list[_Line]] = defaultdict(list)
    for line in lines:
        product = line.book.product
        if line.book.blocked or product is None:
            report.block(line.row, line.book.title, "O livro desta compra não entra. Corrija-o primeiro.")
        elif not product.is_active:
            report.block(line.row, line.book.title, f"O livro {product.number} está inativo no Catálogo. Ative-o e importe outra vez.")
        else:
            groups[line.day, title_key(line.supplier)].append(line)
    for (day, _), group in sorted(groups.items()):
        for start in range(0, len(group), MAX_LINES):
            part = group[start:start + MAX_LINES]
            purchase = register_purchase(
                session, entity_id, HeaderInput(part[0].supplier, day.isoformat(), "", IMPORT_NOTE),
                [LineInput(line.book.product.number, *_values(line.data)) for line in part], actor,
            )
            saved = session.scalars(
                select(BookstorePurchaseLine).where(BookstorePurchaseLine.purchase_id == purchase.id)).all()
            report.purchases.append((
                purchase, sum(row.quantity for row in saved), sum((row.quantity * row.unit_cost for row in saved), Decimal(0))))


def _warn_changed(old_lines: list[tuple[SheetRow, Book]], known: dict[str, _KnownLine], report: Report) -> None:
    """Uma linha ja importada nao entra outra vez: se mudou na folha, a pessoa tem de saber."""
    for row, book in old_lines:
        line = known[row.get("ID_TABLE")]
        if book.product is None or book.product.id != line.product_id or row.get("QUANTIDADE") != str(line.quantity):
            report.warn(
                row, book.title,
                f"Esta linha já entrou na compra {line.purchase_number}, com outro livro ou outra quantidade. "
                "A mudança não entra: corrija a compra no Gênesis.")


def _values(line: LineInput) -> tuple[str, str, str, str]:
    return line.quantity, line.cover_price, line.discount, line.import_key


def import_workbook(session: Session, entity_id: int, content: bytes, actor: Actor) -> Report:
    """Grava o que esta bem e devolve o relatorio. Para simular, quem chama desfaz a transacao."""
    sheets = read_workbook(content, SHEETS)
    lock_entity(session, entity_id)
    line = BookstorePurchaseLine
    known = {
        key: _KnownLine(*values)
        for key, *values in session.execute(
            select(line.import_key, BookstorePurchase.number, line.product_id, line.quantity)
            .join(BookstorePurchase, BookstorePurchase.id == line.purchase_id)
            .where(line.entity_id == entity_id, line.import_key.is_not(None))
        )
    }
    report = Report()
    shelf = _Shelf(report)
    shelf.read_titles(sheets[TITLES])
    lines, old_lines = _read_purchases(shelf, sheets[PURCHASES], known)
    _read_sales(shelf, sheets[SALES])
    catalog = _Catalog(session, entity_id)
    for book in shelf.books:
        if book.blocked:
            continue
        try:
            catalog.save(book, report)
        except CatalogError as error:
            report.block(book.row, book.title, str(error))
            book.blocked = True
    report.books = [book for book in shelf.books if book.product is not None]
    _save_purchases(session, entity_id, lines, actor, report)
    _warn_changed(old_lines, known, report)
    order = {name: position for position, name in enumerate(SHEETS)}
    for notes in (report.blocked, report.warnings):
        notes.sort(key=lambda note: (order[note.sheet], note.row))
    # O mesmo ficheiro sobre os mesmos dados da sempre o mesmo relatorio: assim se sabe se algo mudou depois da simulacao.
    seen = [
        report.blocked, report.warnings, report.known_lines,
        [(book.title, book.code, book.price, book.is_new, book.product.number) for book in report.books],
        [(purchase.number, purchase.supplier_name, purchase.purchased_on, *totals) for purchase, *totals in report.purchases],
    ]
    report.fingerprint = hashlib.sha256(content + repr(seen).encode()).hexdigest()
    return report


__all__ = ["Book", "Note", "Report", "cover_key", "import_workbook", "title_key"]
