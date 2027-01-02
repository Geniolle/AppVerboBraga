"""Faturas enviadas: guardar, ler, rever e registar como compra. docs/specs/cantina-pos-v1.md

O ficheiro grava-se antes de se ler: uma leitura que falhe nunca perde a fotografia. A leitura corre em segundo plano e
so preenche um rascunho. Nada entra no stock sem uma pessoa o rever: quem grava a compra e purchases.register_purchase.
So read_invoice faz commit, porque corre fora do pedido.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from appgenesis.models import (
    CanteenInvoice, CanteenInvoiceAlias, CanteenInvoiceFile, CanteenProduct, CanteenPurchase,
)
from appgenesis.modules.bookstore.book_scan import UNAVAILABLE, ScanError
from appgenesis.modules.bookstore.catalog import CatalogError, lock_entity, sort_key
from appgenesis.modules.bookstore.covers import open_image
from appgenesis.modules.canteen import invoice_scan
from appgenesis.modules.canteen.catalog import ProductInput, list_items, list_products, save_product
from appgenesis.modules.canteen.purchases import HeaderInput, LineInput, register_purchase
from appgenesis.modules.canteen.stock import Actor

logger = logging.getLogger(__name__)

MAX_FILES = 5
MAX_MB = 5  # o Nginx de producao recusa pedidos acima de 6 MB
MAX_BYTES = MAX_MB * 1024 * 1024
# O servico le ate 2576 pixeis no lado maior; as letras pequenas de um talao comprido precisam deles.
PHOTO_SIZE = (2400, 2400)
PDF = "application/pdf"
# As tentativas de invoice_scan acabam antes. Passado isto, o servidor reiniciou a meio da leitura.
STALE_AFTER = timedelta(minutes=6)
STALE = "A leitura parou a meio. Peça para ler outra vez ou preencha à mão."
# Os destinos de uma linha, alem do numero de um artigo.
IGNORE, NEW = "ignorar", "novo"


@dataclass(frozen=True)
class ReviewLine:
    """Uma linha do ecra de rever, ainda em texto."""

    choice: str
    packages: str = ""
    units: str = ""
    paid: str = ""
    text: str = ""
    weighed: bool = False
    name: str = ""
    barcode: str = ""
    price: str = ""
    is_final: bool = True


# ###################################################################################
# (1) LEITURA DA BASE DE DADOS
# ###################################################################################
def get_invoice(session: Session, entity_id: int, number: int) -> CanteenInvoice:
    row = session.scalar(
        select(CanteenInvoice).where(CanteenInvoice.entity_id == entity_id, CanteenInvoice.number == number))
    if row is None:
        raise CatalogError("Esta fatura já não existe.")
    return row


def list_open(session: Session, entity_id: int) -> list[CanteenInvoice]:
    """As que ainda nao sao compras, da mais recente para a mais antiga."""
    return list(session.scalars(
        select(CanteenInvoice)
        .where(CanteenInvoice.entity_id == entity_id, CanteenInvoice.status != "done")
        .order_by(CanteenInvoice.number.desc())))


def of_purchase(session: Session, purchase: CanteenPurchase) -> CanteenInvoice | None:
    return session.scalar(select(CanteenInvoice).where(
        CanteenInvoice.entity_id == purchase.entity_id, CanteenInvoice.purchase_id == purchase.id))


def page_numbers(session: Session, invoice: CanteenInvoice) -> list[int]:
    """Sem trazer os ficheiros."""
    return list(session.scalars(
        select(CanteenInvoiceFile.position)
        .where(CanteenInvoiceFile.invoice_id == invoice.id).order_by(CanteenInvoiceFile.position)))


def get_page(session: Session, invoice: CanteenInvoice, position: int) -> CanteenInvoiceFile:
    row = session.scalar(select(CanteenInvoiceFile).where(
        CanteenInvoiceFile.invoice_id == invoice.id, CanteenInvoiceFile.position == position))
    if row is None:
        raise CatalogError("Esta página não existe.")
    return row


def current_state(invoice: CanteenInvoice) -> tuple[str, str]:
    """(estado, erro). Uma leitura que ficou a meio conta como falhada, sem esperar por ninguem."""
    started = invoice.read_started_at
    started = started if started.tzinfo else started.replace(tzinfo=timezone.utc)
    if invoice.status == "reading" and datetime.now(timezone.utc) - started > STALE_AFTER:
        return "failed", STALE
    return invoice.status, invoice.error or ""


# ###################################################################################
# (2) ENVIAR E LER
# ###################################################################################
def _page(content: bytes) -> tuple[str, bytes]:
    if len(content) > MAX_BYTES:
        raise CatalogError(f"O ficheiro é demasiado grande. O limite é {MAX_MB} MB.")
    if content.startswith(b"%PDF-"):
        return PDF, content
    output = BytesIO()
    # Gravar de novo tira o local e o equipamento da fotografia, e recusa o que so parece uma imagem.
    open_image(content, "A fotografia", PHOTO_SIZE).save(output, "JPEG", quality=85)
    return "image/jpeg", output.getvalue()


def create_invoice(session: Session, entity_id: int, contents: list[bytes], actor: Actor) -> CanteenInvoice:
    """Guarda o PDF ou as fotografias, pronta a ler."""
    contents = [content for content in contents if content]
    if not contents:
        raise CatalogError("Escolha as fotografias ou o PDF da fatura.")
    if len(contents) > MAX_FILES:
        raise CatalogError(f"Uma fatura leva no máximo {MAX_FILES} fotografias.")
    pages = [_page(content) for content in contents]
    if len(pages) > 1 and any(media_type == PDF for media_type, _ in pages):
        raise CatalogError("Envie um só PDF de cada vez, sem fotografias.")
    lock_entity(session, entity_id)
    last = session.scalar(select(func.max(CanteenInvoice.number)).where(CanteenInvoice.entity_id == entity_id))
    invoice = CanteenInvoice(
        entity_id=entity_id, number=(last or 0) + 1, status="reading", read_started_at=datetime.now(timezone.utc),
        created_by_user_id=actor.user_id, created_by_name=actor.name,
    )
    session.add(invoice)
    session.flush()
    session.add_all([
        CanteenInvoiceFile(
            entity_id=entity_id, invoice_id=invoice.id, position=position, media_type=media_type, content=content)
        for position, (media_type, content) in enumerate(pages, start=1)
    ])
    session.flush()
    return invoice


def _locked_open(session: Session, entity_id: int, number: int) -> CanteenInvoice:
    """Bloqueada e por rever: dois separadores abertos nao registam a mesma fatura duas vezes."""
    lock_entity(session, entity_id)
    invoice = get_invoice(session, entity_id, number)
    session.refresh(invoice)
    status, _ = current_state(invoice)
    if status == "reading":
        raise CatalogError("A fatura ainda está a ser lida. Aguarde um momento.")
    if status == "done":
        raise CatalogError("Esta fatura já foi registada.")
    return invoice


def restart_reading(session: Session, entity_id: int, number: int) -> CanteenInvoice:
    invoice = _locked_open(session, entity_id, number)
    invoice.status, invoice.error, invoice.read_started_at = "reading", None, datetime.now(timezone.utc)
    invoice.attempt += 1
    session.flush()
    return invoice


def discard_invoice(session: Session, entity_id: int, number: int) -> None:
    """Apaga a fatura e os ficheiros. So enquanto nao e uma compra."""
    session.delete(_locked_open(session, entity_id, number))
    session.flush()


def read_invoice(make_session: Callable[[], Session], invoice_id: int, attempt: int) -> None:
    """Corre em segundo plano. Nao prende a base de dados enquanto o servico le."""
    with make_session() as session:
        invoice = session.get(CanteenInvoice, invoice_id)
        if invoice is None or invoice.status != "reading" or invoice.attempt != attempt:
            return
        entity_id = invoice.entity_id
        pages = [
            invoice_scan.Page(row.media_type, row.content)
            for row in session.scalars(
                select(CanteenInvoiceFile)
                .where(CanteenInvoiceFile.invoice_id == invoice_id).order_by(CanteenInvoiceFile.position))
        ]
        products = [
            {"number": row.number, "name": row.title, **({"size": row.size} if row.size else {})}
            for row in list_products(session, entity_id, packs=False) if row.is_active
        ]
        suppliers = known_suppliers(session, entity_id)
    found, problem = None, ""
    try:
        found = invoice_scan.scan(pages, products, suppliers)
    except ScanError as error:
        problem = str(error)
    except Exception:  # noqa: BLE001 - ninguem espera por esta funcao: sem isto a fatura ficava "a ler"
        logger.exception("Faturas da Cantina: a leitura falhou")
        problem = UNAVAILABLE
    with make_session() as session:
        values: dict[str, Any] = {"status": "failed", "error": problem}
        if found is not None:
            key = supplier_key(found)
            values = {
                "status": "pending", "error": None, "supplier_key": key, "draft": _draft(session, entity_id, key, found)}
        # Numa so instrucao: se entretanto a fatura foi descartada ou se pediu outra leitura, esta nao conta.
        session.execute(update(CanteenInvoice).where(
            CanteenInvoice.id == invoice_id, CanteenInvoice.status == "reading", CanteenInvoice.attempt == attempt,
        ).values(**values))
        session.commit()


# ###################################################################################
# (3) RASCUNHO: O QUE SE LEU, COM OS ARTIGOS JA ESCOLHIDOS
# ###################################################################################
def known_suppliers(session: Session, entity_id: int) -> list[str]:
    names = {item.name for item in list_items(session, entity_id, "supplier") if item.is_active}
    names |= set(session.scalars(
        select(CanteenPurchase.supplier_name).where(CanteenPurchase.entity_id == entity_id).distinct()))
    return sorted(names, key=sort_key)


def _key(value: str, limit: int) -> str:
    """Sem acentos, maiusculas nem pontuacao: «COCA-COLA 33CL» e «Coca Cola 33cl» sao a mesma linha."""
    return " ".join(re.findall(r"\w+", sort_key(value)))[:limit]


def supplier_key(found: invoice_scan.ScannedInvoice) -> str | None:
    return (f"nif {found.tax_id}" if len(found.tax_id) == 9 else _key(found.supplier, 160)) or None


def _supplier_name(session: Session, entity_id: int, key: str | None, read: str) -> str:
    """O nome que a pessoa confirmou da ultima vez; senao o que ja se usa; senao o que esta impresso."""
    if key:
        confirmed = session.scalar(
            select(CanteenPurchase.supplier_name)
            .join(CanteenInvoice, CanteenInvoice.purchase_id == CanteenPurchase.id)
            .where(CanteenInvoice.entity_id == entity_id, CanteenInvoice.supplier_key == key)
            .order_by(CanteenInvoice.number.desc()).limit(1))
        if confirmed:
            return confirmed
    return next(
        (name for name in known_suppliers(session, entity_id) if _key(name, 160) == _key(read, 160)), read)


def _amount(value: Decimal | None) -> str:
    return "" if value is None else f"{value:.2f}".replace(".", ",")


def _draft(
    session: Session, entity_id: int, key: str | None, found: invoice_scan.ScannedInvoice
) -> dict[str, Any]:
    active = [row for row in list_products(session, entity_id, packs=False) if row.is_active]
    numbers, codes = {row.number: row for row in active}, {row.barcode: row for row in active if row.barcode}
    ids = {row.id: row for row in active}
    known = {
        row.line_key: row for row in session.scalars(select(CanteenInvoiceAlias).where(
            CanteenInvoiceAlias.entity_id == entity_id, CanteenInvoiceAlias.supplier_key == key))
    } if key else {}
    lines = []
    for line in found.lines:
        units, source = line.units, ""
        alias = known.get(_key(line.text, 200))
        product = codes.get(line.barcode) if line.barcode else None
        if product is not None:
            source = "codigo"
        elif alias is not None and alias.product_id in ids:
            product, source = ids[alias.product_id], "memoria"
        elif line.product_number in numbers:
            product, source = numbers[line.product_number], "sugestao"
        if alias is not None and product is not None and alias.product_id == product.id and not line.weighed:
            units = alias.units_per_package
        refund = line.paid is not None and line.paid < 0
        lines.append({
            "text": line.text, "choice": IGNORE if refund else str(product.number) if product else "",
            "source": "" if refund else source, "weighed": line.weighed, "packages": str(line.packages),
            "units": str(units), "paid": _amount(line.paid), "name": line.name or line.text[:120],
            "barcode": line.barcode, "price": "", "is_final": True,
        })
    return {
        "supplier": _supplier_name(session, entity_id, key, found.supplier), "date": found.issued_on,
        "invoice": found.invoice_number, "total": _amount(found.total), "notes": "", "lines": lines,
    }


# ###################################################################################
# (4) REGISTAR
# ###################################################################################
def _remember(
    session: Session, invoice: CanteenInvoice, lines: Iterable[tuple[ReviewLine, CanteenProduct]]
) -> None:
    """Da proxima vez, esta linha deste fornecedor ja vem com o artigo certo."""
    if not invoice.supplier_key:
        return
    known = {
        row.line_key: row for row in session.scalars(select(CanteenInvoiceAlias).where(
            CanteenInvoiceAlias.entity_id == invoice.entity_id,
            CanteenInvoiceAlias.supplier_key == invoice.supplier_key))
    }
    for line, product in lines:
        key = _key(line.text, 200)
        if not key:
            continue
        row = known.get(key)
        if row is None:
            row = known[key] = CanteenInvoiceAlias(
                entity_id=invoice.entity_id, supplier_key=invoice.supplier_key, line_key=key)
            session.add(row)
        row.product_id = product.id
        # Uma compra a peso nao ensina quantas unidades traz a proxima.
        row.units_per_package = 1 if line.weighed else int(line.units.strip() or "1")


def register_invoice(
    session: Session, entity_id: int, number: int, header: HeaderInput, total: str, lines: list[ReviewLine],
    actor: Actor, can_create_products: bool,
) -> CanteenPurchase:
    """Cria os artigos novos, regista a compra e guarda o que se aprendeu. Ou tudo, ou nada."""
    invoice = _locked_open(session, entity_id, number)
    kept: list[tuple[int, ReviewLine, CanteenProduct]] = []
    products = {row.number: row for row in list_products(session, entity_id, packs=False)}
    for position, line in enumerate(lines, start=1):
        if line.choice == IGNORE:
            continue
        try:
            if line.choice == NEW:
                if not can_create_products:
                    raise CatalogError("não tem permissão para criar artigos no Catálogo.")
                product = save_product(session, entity_id, ProductInput(
                    title=line.name, barcode=line.barcode, price=line.price, is_final=line.is_final))
            else:
                product = products.get(int(line.choice)) if re.fullmatch(r"[0-9]{1,9}", line.choice) else None
                if product is None:
                    raise CatalogError("escolha o artigo, crie um novo ou ignore a linha.")
        except CatalogError as error:
            raise CatalogError(f"Linha {position}{f', {line.text}' if line.text else ''}: {error}") from error
        kept.append((position, line, product))
    if not kept:
        raise CatalogError("Nenhuma linha entra no stock. Escolha um artigo ou descarte a fatura.")
    purchase = register_purchase(session, entity_id, header, [
        LineInput(product.number, line.packages, line.units, line.paid, position=position, can_be_free=True)
        for position, line, product in kept
    ], actor)
    _remember(session, invoice, [(line, product) for _, line, product in kept])
    chosen = {position: str(product.number) for position, _, product in kept}
    # Se a compra for anulada, a fatura volta com isto, e nao com a primeira leitura.
    invoice.draft = {
        "supplier": header.supplier, "date": header.purchased_on, "invoice": header.invoice_number, "total": total,
        "notes": header.notes,
        "lines": [
            {**line_values(line), "choice": chosen.get(position, line.choice)}
            for position, line in enumerate(lines, start=1)
        ],
    }
    invoice.status, invoice.error, invoice.purchase_id = "done", None, purchase.id
    session.flush()
    return purchase


def line_values(line: ReviewLine) -> dict[str, Any]:
    """Uma linha do ecra, no formato do rascunho."""
    return {
        "text": line.text, "choice": line.choice, "source": "", "weighed": line.weighed, "packages": line.packages,
        "units": line.units, "paid": line.paid, "name": line.name, "barcode": line.barcode, "price": line.price,
        "is_final": line.is_final,
    }


__all__ = [
    "IGNORE", "MAX_BYTES", "MAX_FILES", "NEW", "PDF", "ReviewLine", "create_invoice", "current_state", "discard_invoice",
    "get_invoice", "get_page", "known_suppliers", "line_values", "list_open", "of_purchase", "page_numbers",
    "read_invoice", "register_invoice", "restart_reading",
]
