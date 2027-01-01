"""Importacao da folha AppVerboCafé: artigos, menus, listas e compras antigas. docs/specs/cantina-pos-v1.md, secao 8

A simulacao e a propria importacao, desfeita no fim por quem chama: o relatorio nunca promete o que a gravacao recusa.
Nenhuma funcao faz commit. Um artigo, um menu ou uma compra que ja exista nunca muda.
As vendas antigas e o stock da folha nao entram: o stock fica o das compras, para acertar com uma contagem.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import CanteenList, CanteenProduct, CanteenPurchase, CanteenPurchaseLine
from appgenesis.modules.bookstore.importing import Note, cover_key, title_key
from appgenesis.modules.bookstore.workbook import SheetRow, parse_day, parse_money, read_workbook
from appgenesis.modules.canteen.catalog import (
    MAX_PACK_ITEMS, CatalogError, PackItemInput, ProductInput, clean_text, list_items, list_products, lock_entity,
    save_item, save_product, sort_key,
)
from appgenesis.modules.canteen.purchases import MAX_LINES, HeaderInput, LineInput, register_purchase, today
from appgenesis.modules.canteen.stock import Actor, parse_quantity

PRODUCTS, STOCK, PACKS, PURCHASES, SALES = "VC_PRODUTOS", "VC_STOCK", "VC_PACK", "VC_COMPRAS", "VC_VENDAS"
SHEETS = {
    PRODUCTS: ("ARTIGO", "MARCA", "PESO/VOLUME", "CATEGORIA", "EAN", "IMG PRODUTO"),
    STOCK: ("ARTIGO", "EAN", "PREÇO DE VENDA"),
    PACKS: ("MENU COMBINADO", "PRODUTO1", "EAN1", "QUANTIDADE1", "ATIVO", "PREÇO FINAL"),
    PURCHASES: (
        "ID_TABLE", "DATA DA COMPRA", "FORMA DE PAGAMENTO", "FORNECEDOR", "ARTIGO", "EAN", "QUANTIDADE", "VALOR PAGO",
        "QUANTIDADE DE UNIDADES", "PREÇO DE VENDA",
    ),
    SALES: ("ID_INTERNO", "DATA", "VALOR A PAGAR", "FORMA DE PAGAMENTO"),
}
PACK_BLOCKS = range(1, 11)
MAX_KEY = 40
DONATION = "doac"  # DOAÇÃO, sem acentos
IMPORT_NOTE = "Importada da folha AppVerboCafé."


@dataclass
class Item:
    """Um artigo da folha, juntando as linhas que falam dele."""

    title: str
    brand: str
    size: str
    category: str
    code: str
    row: SheetRow
    image: str = ""
    price: Decimal | None = None
    price_from: tuple[bool, date, int] | None = None
    in_active_pack: bool = False
    blocked: bool = False
    is_new: bool = False
    product: CanteenProduct | None = None
    # Falso numa materia-prima: esta so nas compras, ou tem PRODUTO FINAL a falso.
    is_final: bool = True

    @property
    def key(self) -> tuple[str, str, str]:
        return title_key(self.title), title_key(self.brand), title_key(self.size)

    def offer_price(self, price: Decimal | None, from_stock: bool, day: date | None, row: int) -> None:
        """Vale o preco do VC_STOCK; sem ele, o da compra mais recente."""
        origin = (from_stock, day or date.min, row)
        if price is not None and (self.price_from is None or origin > self.price_from):
            self.price, self.price_from = price, origin


@dataclass
class Report:
    blocked: list[Note] = field(default_factory=list)
    warnings: list[Note] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    # (menu, ja existia, o que leva)
    packs: list[tuple[CanteenProduct, bool, str]] = field(default_factory=list)
    purchases: list[tuple[CanteenPurchase, int, Decimal]] = field(default_factory=list)
    credits: list[tuple[SheetRow, date | None]] = field(default_factory=list)
    known_lines: int = 0
    fingerprint: str = ""

    @property
    def new_items(self) -> list[Item]:
        return [item for item in self.items if item.is_new]

    @property
    def new_packs(self) -> list[tuple[CanteenProduct, bool, str]]:
        return [row for row in self.packs if not row[1]]

    def block(self, row: SheetRow, item: str, message: str) -> None:
        self.blocked.append(Note(row.sheet, row.number, item, message))

    def warn(self, row: SheetRow, item: str, message: str) -> None:
        self.warnings.append(Note(row.sheet, row.number, item, message))


def _past(day: date | None) -> date | None:
    """Uma data que nao pode ser verdade nao decide nada."""
    return day if day and 2000 <= day.year and day <= today() else None


def _label(text: str) -> tuple[str, str, str, str]:
    """«ARTIGO: MARCA: PESO: CATEGORIA», como as compras e os menus escrevem um artigo."""
    parts = [part.strip() for part in text.split(":")]
    return tuple((parts + ["", "", ""])[:4])


# ###################################################################################
# (1) ARTIGOS DA FOLHA
# ###################################################################################
class _Shelf:
    """Os artigos da folha, procurados por codigo e, sem ele, por nome, marca e peso."""

    def __init__(self, report: Report) -> None:
        self.report = report
        self.items: list[Item] = []
        self.by_code: dict[str, Item] = {}
        self.by_key: dict[tuple[str, str, str], list[Item]] = defaultdict(list)

    def add(self, row: SheetRow, title: str, brand: str, size: str, category: str, code: str) -> Item:
        item = Item(title, brand, size, category, code, row, cover_key(row.get("IMG PRODUTO")))
        self.items.append(item)
        self.by_key[item.key].append(item)
        if code:
            self.by_code[code] = item
        return item

    def read_products(self, rows: list[SheetRow]) -> None:
        for row in rows:
            title, code = row.get("ARTIGO"), row.get("EAN")
            if not title:
                if code:
                    self.report.block(row, "-", "Falta o nome do artigo.")
                continue
            values = (title, row.get("MARCA"), row.get("PESO/VOLUME"), row.get("CATEGORIA"))
            same_code = self.by_code.get(code) if code else None
            same = self.by_key.get(tuple(title_key(value) for value in values[:3]), [])
            if same_code and title_key(same_code.title) != title_key(title):
                message = "O código {} também está na linha {}, noutro artigo. Nenhum dos dois entra."
                if not same_code.blocked:
                    self.report.block(same_code.row, same_code.title, message.format(code, row.number))
                self.report.block(row, title, message.format(code, same_code.row.number))
                same_code.blocked = True
            elif same_code or (same and not code):
                known = same_code or same[0]
                self.report.warn(row, title, f"Repete a linha {known.row.number}. Entra um só artigo.")
            else:
                if same:
                    self.report.warn(
                        row, title, f"O mesmo artigo está na linha {same[0].row.number} com outro código. Entram os dois.")
                self.add(row, *values, code).is_final = row.get("PRODUTO FINAL") != "FALSE"

    def find(self, code: str, label: str) -> Item | None:
        """CatalogError quando ha mais de uma hipotese."""
        if code and code in self.by_code:
            return self.by_code[code]
        if code or not label:
            return None
        title, brand, size, _ = _label(label)
        same = self.by_key.get((title_key(title), title_key(brand), title_key(size)), [])
        if len(same) > 1:
            raise CatalogError("Há mais de um artigo com este nome. Indique o EAN.")
        return same[0] if same else None

    def read_prices(self, rows: list[SheetRow]) -> None:
        for row in rows:
            item = self.by_code.get(row.get("EAN"))
            if item is not None:
                item.offer_price(parse_money(row.get("PREÇO DE VENDA")), True, None, row.number)


# ###################################################################################
# (2) MENUS, COMPRAS E VENDAS DA FOLHA
# ###################################################################################
@dataclass(frozen=True)
class _Pack:
    row: SheetRow
    title: str
    price: Decimal
    parts: dict[int, tuple[Item, int]]


@dataclass(frozen=True)
class _KnownLine:
    """Uma linha de compra que ja veio da folha."""

    purchase_number: int
    product_id: int
    quantity: int


@dataclass(frozen=True)
class _Line:
    row: SheetRow
    item: Item
    day: date
    supplier: str
    invoice: str
    is_donation: bool
    data: LineInput


def _read_packs(shelf: _Shelf, rows: list[SheetRow]) -> list[_Pack]:
    report, packs, seen = shelf.report, [], set()
    for row in rows:
        title = row.get("MENU COMBINADO")
        if not title:
            continue
        if row.get("ATIVO") != "TRUE":
            report.warn(row, title, "O combo está inativo na folha. Não entra.")
            continue
        try:
            if title_key(title) in seen:
                raise CatalogError("Este combo está em mais de uma linha.")
            price = parse_money(row.get("PREÇO FINAL"))
            if price is None:
                raise CatalogError("Falta o PREÇO FINAL.")
            parts: dict[int, tuple[Item, int]] = {}
            for block in PACK_BLOCKS:
                code, label = row.get(f"EAN{block}"), row.get(f"PRODUTO{block}")
                if not code and not label:
                    continue
                item = shelf.find(code, label)
                if item is None or item.blocked:
                    raise CatalogError(f"O artigo {_label(label)[0] or code} não entra. Corrija-o primeiro.")
                quantity = parse_quantity(row.get(f"QUANTIDADE{block}") or "1")
                parts[id(item)] = (item, quantity + parts.get(id(item), (item, 0))[1])
            if not 1 <= len(parts) <= MAX_PACK_ITEMS:
                raise CatalogError("O combo não tem artigos.")
        except CatalogError as error:
            report.block(row, title, str(error))
            continue
        seen.add(title_key(title))
        for item, _ in parts.values():
            item.in_active_pack = True
        packs.append(_Pack(row, title, price, parts))
    return packs


def _units(row: SheetRow, item: Item, report: Report) -> tuple[str, str]:
    """Quantas embalagens e quantas unidades traz cada uma. Conta a QUANTIDADE DE UNIDADES, que e o total."""
    total, packages = row.get("QUANTIDADE DE UNIDADES"), row.get("QUANTIDADE")
    if not total:
        if not packages:
            raise CatalogError("Falta a QUANTIDADE DE UNIDADES.")
        report.warn(row, item.title, f"Falta a QUANTIDADE DE UNIDADES. Entram {packages}, como na QUANTIDADE.")
        total = packages
    units = parse_quantity(total)
    if packages.isdigit() and int(packages) and units % int(packages) == 0:
        return packages, str(units // int(packages))
    return str(units), "1"


def _purchase_line(row: SheetRow, item: Item, day: date | None, report: Report) -> _Line:
    """A linha pronta a registar, ou CatalogError com o que falta."""
    key, supplier = row.get("ID_TABLE"), row.get("FORNECEDOR")
    if not key or len(key) > MAX_KEY:
        raise CatalogError("Falta o ID_TABLE, ou é demasiado longo.")
    if item.blocked:
        raise CatalogError("O artigo desta compra não entra. Corrija-o primeiro.")
    if day is None:
        raise CatalogError(f"Data da compra inválida: {row.get('DATA DA COMPRA') or 'vazia'}.")
    if not supplier:
        raise CatalogError("Falta o fornecedor.")
    # O que a gravacao recusaria sem dizer a linha da folha.
    clean_text(supplier, 160, "Fornecedor")
    invoice = clean_text(row.get("Nª FACTURA") or row.get("Nº FACTURA"), 80, "Fatura")
    packages, units = _units(row, item, report)
    is_donation, paid = sort_key(row.get("FORMA DE PAGAMENTO")).startswith(DONATION), parse_money(row.get("VALOR PAGO"))
    if is_donation and paid is not None:
        report.warn(row, item.title, "É uma doação com valor pago. Entra como doação, a custo zero.")
    if not is_donation and paid is None:
        raise CatalogError("Falta o VALOR PAGO. Se foi oferecido, escreva DOAÇÃO na forma de pagamento.")
    data = LineInput(None, packages, units, "" if is_donation else f"{paid:.2f}", key)
    return _Line(row, item, day, supplier, "" if is_donation else invoice, is_donation, data)


def _read_purchases(
    shelf: _Shelf, rows: list[SheetRow], known: dict[str, _KnownLine],
) -> tuple[list[_Line], list[tuple[SheetRow, Item]]]:
    """As linhas novas prontas a registar e as que ja foram importadas, com o artigo que a folha lhes da agora."""
    report, lines, old_lines = shelf.report, [], []
    repeated = {key for key, times in Counter(row.get("ID_TABLE") for row in rows).items() if key and times > 1}
    for row in rows:
        label, code = row.get("ARTIGO"), row.get("EAN")
        if not label and not code:
            continue
        title, brand, size, category = _label(label)
        imported = row.get("ID_TABLE") in known
        report.known_lines += imported
        try:
            item = shelf.find(code, label)
            if item is None:
                if not title:
                    raise CatalogError("Falta o artigo.")
                item = shelf.add(row, title, brand, size, category, code)
                item.is_final = False
                report.warn(
                    row, title,
                    f"O artigo não está no separador {PRODUCTS}. Entra como matéria-prima, com os dados da compra.")
            day = _past(parse_day(row.get("DATA DA COMPRA")))
            item.offer_price(parse_money(row.get("PREÇO DE VENDA")), False, day, row.number)
            if imported:
                old_lines.append((row, item))
                continue
            if row.get("ID_TABLE") in repeated:
                raise CatalogError(f"O ID_TABLE {row.get('ID_TABLE')} está em mais de uma linha.")
            lines.append(_purchase_line(row, item, day, report))
            if title and title_key(title) != title_key(item.title):
                report.warn(row, title, f"O código é do artigo «{item.title}». A compra entra nesse artigo.")
        except CatalogError as error:
            if not imported:
                report.block(row, title or code, str(error))
    return lines, old_lines


def _read_sales(rows: list[SheetRow], report: Report) -> None:
    """Das vendas antigas so sai a lista das vendas a credito, para ver se ficou alguma por receber."""
    for row in rows:
        if sort_key(row.get("FORMA DE PAGAMENTO")).startswith("credit"):
            report.credits.append((row, _past(parse_day(row.get("DATA")))))


# ###################################################################################
# (3) GRAVAR
# ###################################################################################
class _Catalog:
    """O que ja existe no Genesis, para nao repetir nem alterar."""

    def __init__(self, session: Session, entity_id: int) -> None:
        self.session, self.entity_id = session, entity_id
        self.lists: dict[tuple[str, str], CanteenList] = {
            (row.kind, title_key(row.name)): row for row in list_items(session, entity_id)
        }
        brands = {row.id: row.name for row in self.lists.values()}
        self.by_code: dict[str, CanteenProduct] = {}
        self.by_key: dict[tuple[str, str, str], list[CanteenProduct]] = defaultdict(list)
        self.packs: dict[str, CanteenProduct] = {}
        for product in list_products(session, entity_id):
            if product.barcode:
                self.by_code[product.barcode] = product
            if product.is_pack:
                self.packs[title_key(product.title)] = product
            else:
                key = (title_key(product.title), title_key(brands.get(product.brand_id, "")), title_key(product.size or ""))
                self.by_key[key].append(product)

    def find(self, item: Item, report: Report) -> CanteenProduct | None:
        found = self.by_code.get(item.code) if item.code else None
        if found is not None:
            if found.is_pack:
                raise CatalogError(f"O código {item.code} já é do combo {found.title}.")
            return found
        same = [row for row in self.by_key.get(item.key, []) if not item.code or row.barcode is None]
        if len(same) > 1:
            raise CatalogError("Há mais de um artigo com este nome no Catálogo do Gênesis.")
        if same and item.code:
            report.warn(
                item.row, item.title,
                f"Já está no Catálogo sem código de barras (artigo {same[0].number}). Acrescente lá o código {item.code}.")
        return same[0] if same else None

    def list_id(self, kind: str, name: str, item: Item, report: Report) -> str:
        if not title_key(name):
            return ""
        key = (kind, title_key(name))
        if key not in self.lists:
            self.lists[key] = save_item(self.session, self.entity_id, kind, name)
        row = self.lists[key]
        if not row.is_active:
            report.warn(item.row, item.title, f"{row.name} está inativo no Catálogo. O artigo entra sem esse valor.")
            return ""
        return str(row.id)

    def save(self, item: Item, report: Report) -> None:
        item.product = self.find(item, report)
        if item.product is not None:
            return
        item.product = save_product(
            self.session, self.entity_id,
            ProductInput(
                title=item.title, size=item.size, barcode=item.code, price=f"{item.price or 0:.2f}",
                is_active=item.price is not None or item.in_active_pack or not item.is_final, is_final=item.is_final,
                category_id=self.list_id("category", item.category, item, report),
                brand_id=self.list_id("brand", item.brand, item, report),
            ),
        )
        item.is_new = True
        if item.price is None and item.is_final:
            report.warn(
                item.row, item.title,
                "Sem preço de venda. Entra só para os combos que o levam: avulso não aparece no ponto de venda."
                if item.in_active_pack else "Sem preço de venda. Entra inativo: indique o preço no Catálogo.")

    def save_pack(self, pack: _Pack, report: Report) -> None:
        contents = " + ".join(f"{quantity} × {item.title}" for item, quantity in pack.parts.values())
        known = self.packs.get(title_key(pack.title))
        if known is not None:
            report.packs.append((known, True, contents))
            return
        if any(item.blocked or item.product is None for item, _ in pack.parts.values()):
            raise CatalogError("Um artigo deste combo não entra. Corrija-o primeiro.")
        row = save_product(
            self.session, self.entity_id,
            ProductInput(
                title=pack.title, price=f"{pack.price:.2f}",
                items=tuple(PackItemInput(item.product.number, str(quantity)) for item, quantity in pack.parts.values()),
            ),
            is_pack=True,
        )
        report.packs.append((row, False, contents))


def _groups(lines: list[_Line], report: Report) -> list[list[_Line]]:
    """Uma compra por fatura; sem fatura, por dia e fornecedor. Da mais antiga para a mais recente, como o custo medio."""
    groups: dict[tuple, list[_Line]] = defaultdict(list)
    for line in lines:
        product = line.item.product
        if line.item.blocked or product is None:
            report.block(line.row, line.item.title, "O artigo desta compra não entra. Corrija-o primeiro.")
            continue
        if not product.is_active:
            # Sem preco de venda nao se vende, mas a compra tem de entrar: o artigo fica ativo, sem preco.
            if not line.item.is_new:
                report.block(
                    line.row, line.item.title,
                    f"O artigo {product.number} está inativo no Catálogo. Ative-o e importe outra vez.")
                continue
        supplier = title_key(line.supplier)
        groups[(supplier, title_key(line.invoice)) if line.invoice else (supplier, line.day, line.is_donation)].append(line)
    return sorted(groups.values(), key=lambda group: (min(line.day for line in group), group[0].row.number))


def _save_purchases(session: Session, entity_id: int, lines: list[_Line], actor: Actor, report: Report) -> None:
    for group in _groups(lines, report):
        first, day = group[0], min(line.day for line in group)
        waiting = {line.item.product.id: line.item.product for line in group if not line.item.product.is_active}
        for product in waiting.values():
            product.is_active = True
        for start in range(0, len(group), MAX_LINES):
            part = group[start:start + MAX_LINES]
            invoice, notes = first.invoice, IMPORT_NOTE
            if invoice and session.scalar(
                select(CanteenPurchase.id).where(
                    CanteenPurchase.entity_id == entity_id, CanteenPurchase.voided_at.is_(None),
                    func.lower(CanteenPurchase.invoice_number) == invoice.lower(),
                ).limit(1)
            ):
                # O resto de uma fatura que ja entrou: a mesma fatura nao se regista duas vezes.
                invoice, notes = "", f"{IMPORT_NOTE} Fatura {invoice}, já noutra compra."
            purchase = register_purchase(
                session, entity_id, HeaderInput(first.supplier, day.isoformat(), invoice, notes, first.is_donation),
                [
                    LineInput(line.item.product.number, line.data.packages, line.data.units, line.data.total, line.data.import_key)
                    for line in part
                ],
                actor,
            )
            saved = session.scalars(
                select(CanteenPurchaseLine).where(CanteenPurchaseLine.purchase_id == purchase.id)).all()
            report.purchases.append((
                purchase, sum(row.quantity for row in saved), sum((row.total for row in saved), Decimal("0"))))
        for product in waiting.values():
            product.is_active = False
        session.flush()


def _warn_changed(old_lines: list[tuple[SheetRow, Item]], known: dict[str, _KnownLine], report: Report) -> None:
    """Uma linha ja importada nao entra outra vez: se mudou na folha, a pessoa tem de saber."""
    for row, item in old_lines:
        line = known[row.get("ID_TABLE")]
        units = row.get("QUANTIDADE DE UNIDADES") or row.get("QUANTIDADE")
        if item.product is None or item.product.id != line.product_id or units != str(line.quantity):
            report.warn(
                row, item.title,
                f"Esta linha já entrou na compra {line.purchase_number}, com outro artigo ou outra quantidade. "
                "A mudança não entra: corrija a compra no Gênesis.")


def import_workbook(session: Session, entity_id: int, content: bytes, actor: Actor) -> Report:
    """Grava o que esta bem e devolve o relatorio. Para simular, quem chama desfaz a transacao."""
    sheets = read_workbook(content, SHEETS)
    lock_entity(session, entity_id)
    line = CanteenPurchaseLine
    known = {
        key: _KnownLine(*values)
        for key, *values in session.execute(
            select(line.import_key, CanteenPurchase.number, line.product_id, line.quantity)
            .join(CanteenPurchase, CanteenPurchase.id == line.purchase_id)
            .where(line.entity_id == entity_id, line.import_key.is_not(None))
        )
    }
    report = Report()
    shelf = _Shelf(report)
    shelf.read_products(sheets[PRODUCTS])
    shelf.read_prices(sheets[STOCK])
    lines, old_lines = _read_purchases(shelf, sheets[PURCHASES], known)
    packs = _read_packs(shelf, sheets[PACKS])
    _read_sales(sheets[SALES], report)
    catalog = _Catalog(session, entity_id)
    for item in shelf.items:
        if item.blocked:
            continue
        try:
            catalog.save(item, report)
        except CatalogError as error:
            report.block(item.row, item.title, str(error))
            item.blocked = True
    report.items = [item for item in shelf.items if item.product is not None]
    for pack in packs:
        try:
            catalog.save_pack(pack, report)
        except CatalogError as error:
            report.block(pack.row, pack.title, str(error))
    _save_purchases(session, entity_id, lines, actor, report)
    _warn_changed(old_lines, known, report)
    order = {name: position for position, name in enumerate(SHEETS)}
    for notes in (report.blocked, report.warnings):
        notes.sort(key=lambda note: (order[note.sheet], note.row))
    # O mesmo ficheiro sobre os mesmos dados da sempre o mesmo relatorio: assim se sabe se algo mudou depois da simulacao.
    seen = [
        report.blocked, report.warnings, report.known_lines,
        [(item.title, item.code, item.price, item.is_new, item.is_final, item.product.number) for item in report.items],
        [(pack.title, pack.price, existed, contents) for pack, existed, contents in report.packs],
        [(purchase.number, purchase.supplier_name, purchase.purchased_on, *totals) for purchase, *totals in report.purchases],
    ]
    report.fingerprint = hashlib.sha256(content + repr(seen).encode()).hexdigest()
    return report


__all__ = ["Item", "Report", "SHEETS", "import_workbook"]
