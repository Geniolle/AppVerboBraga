"""Ponto de venda: uma pagina propria e os pedidos que ela faz, em JSON.

Abrir, movimentar e fechar a caixa sao daqui: quem vende fecha a caixa, mesmo sem o menu Caixa.
Cada resposta traz o estado atual dos livros e da caixa, para o ecra se corrigir quando o pedido e recusado.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from email.message import EmailMessage
from typing import Annotated, Any
from uuid import UUID

import segno
from fastapi import APIRouter, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings as app_settings
from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import BookstoreCashSession
from appgenesis.models.bookstore import BOOK_LIST_KINDS
from appgenesis.modules.bookstore import cash as cash_service
from appgenesis.modules.bookstore import campaigns, catalog, credit, points, receipts, sales, settings
from appgenesis.modules.bookstore.buyers import Buyer
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.customers import CustomerInput, buyer_names
from appgenesis.modules.bookstore.payment_methods import ensure_methods, list_methods
from appgenesis.modules.bookstore.sales import PaymentInput, SaleDetail, SaleLineInput
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.checkin import checkin_url
from appgenesis.routes.bookstore.access import NO_ACCESS, MenuAccess, open_menu
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.request_cache import cached_request
from appgenesis.services.system_fields import format_created_at_v1
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "livraria_pos"
ROUTE = MODULE_MENUS[MENU_KEY].route
NO_STORE = {"Cache-Control": "no-store"}
MAX_LINES = 200
NO_PERMISSION = "Não tem permissão para esta ação."

Number = Annotated[int, Field(strict=True, ge=1, le=999_999_999)]
Cents = Annotated[int, Field(strict=True, ge=0, le=9_999_999)]
# Centesimos de percentagem: 10 % sao 1000.
Percent = Annotated[int, Field(strict=True, ge=0, le=10_000)]


# ###################################################################################
# (1) PEDIDOS: O DINHEIRO VEM SEMPRE EM CENTIMOS INTEIROS
# ###################################################################################
class SaleLineBody(BaseModel):
    book: Number
    quantity: Annotated[int, Field(strict=True, ge=1, le=9999)]
    price: Cents
    percent: Percent = 0
    # A percentagem da campanha que o ecra mostrava.
    campaign: Percent = 0


class PaymentBody(BaseModel):
    method: Number
    amount: Cents
    tendered: Cents | None = None


class CustomerBody(BaseModel):
    """Uma pessoa dos Contactos, ou nome e telefone. entity: a entidade da pessoa; sem ela, a da loja."""

    entity: Number | None = None
    member: Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)] | None = None
    name: Annotated[str, Field(max_length=2000)] = ""
    phone: Annotated[str, Field(max_length=2000)] = ""


class SaleBody(BaseModel):
    request_id: UUID
    lines: Annotated[list[SaleLineBody], Field(min_length=1, max_length=MAX_LINES)]
    payments: Annotated[list[PaymentBody], Field(min_length=1, max_length=sales.MAX_PAYMENTS)]
    customer: CustomerBody | None = None
    checkin: Number | None = None
    voucher: Number | None = None


class CustomerSearchBody(BaseModel):
    text: Annotated[str, Field(max_length=120)]


class DebtBody(BaseModel):
    number: Number
    payment: PaymentBody
    # A divida que a pessoa via no ecra.
    due: Cents


class ReceiptBody(BaseModel):
    number: Number
    # Vazio: o email da pessoa da venda.
    email: Annotated[str, Field(max_length=2000)] = ""


class VoidBody(BaseModel):
    number: Number
    reason: Annotated[str, Field(max_length=2000)]
    # O que nao foi pago em dinheiro ja foi devolvido no terminal ou na aplicacao.
    returned: bool = False


class OpenBody(BaseModel):
    amount: Cents


class MovementBody(BaseModel):
    kind: str
    amount: Cents
    notes: Annotated[str, Field(max_length=2000)]


class CloseBody(BaseModel):
    number: Number
    expected: Annotated[int, Field(strict=True)]
    # {valor da nota ou moeda em centimos: quantidade}
    pieces: dict[int, Annotated[int, Field(strict=True, ge=0, le=cash_service.MAX_PIECES)]]
    notes: Annotated[str, Field(max_length=2000)] = ""
    # O que se entrega a Tesouraria. O resto fica na gaveta.
    delivered: Cents = 0


# ###################################################################################
# (2) ESTADO DO ECRA
# ###################################################################################
def _cents(value: Decimal) -> int:
    return int(value * 100)


def _euros(cents: int) -> Decimal:
    return Decimal(cents) / 100


def _cash_state(session: Session, entity_id: int) -> dict[str, Any] | None:
    cash = cash_service.current_cash(session, entity_id)
    if cash is None:
        return None
    totals = cash_service.cash_totals(session, entity_id, [cash])[cash.id]
    return {
        "number": cash.number,
        "opened_at": format_created_at_v1(cash.opened_at),
        "opened_by": cash.opened_by_name,
        "stale": cash_service.is_stale(cash),
        "opening": _cents(totals.opening),
        "drawer_sales": _cents(totals.drawer_sales),
        "drawer_debts": _cents(totals.drawer_debts),
        "credit": _cents(totals.credit),
        "other_methods": [
            {"name": name, "amount": _cents(amount)} for name, amount, in_drawer in totals.methods if not in_drawer
        ],
        "other_refunds": [
            {"name": name, "amount": _cents(amount)} for name, amount, in_drawer in totals.refunds if not in_drawer
        ],
        "reinforcement": _cents(totals.movements.get("reinforcement", cash_service.ZERO)),
        "handover": _cents(totals.movements.get("handover", cash_service.ZERO)),
        "refund": _cents(totals.movements.get("refund", cash_service.ZERO)),
        "expected": _cents(totals.expected),
        "sales": totals.sales_count,
        "movements": [
            {
                "kind": row.kind, "amount": _cents(row.amount), "notes": row.notes or "",
                "at": format_created_at_v1(row.created_at), "by": row.created_by_name,
            }
            for row in reversed(cash_service.list_cash_movements(session, cash))
        ],
    }


def _sale_state(detail: SaleDetail) -> dict[str, Any]:
    sale = detail.sale
    return {
        "number": sale.number,
        "document": sale.document_number,
        "at": format_created_at_v1(sale.sold_at),
        "by": sale.seller_name,
        "total": _cents(sale.total),
        "customer": detail.customer_name,
        # Uma pessoa com ligacao: o comprovativo pode ir para o email dela.
        "person": sale.customer_member_id is not None,
        "due": _cents(detail.due),
        "discount": _cents(sale.discount_total),
        "voucher": _cents(detail.voucher),
        "campaigns": detail.campaigns,
        "points": sale.points,
        "books": sum(line.quantity for line in detail.lines),
        "lines": [
            {
                "title": line.title, "quantity": line.quantity, "price": _cents(line.unit_price), "discount": _cents(line.discount_amount),
                "total": _cents(line.line_total),
            }
            for line in detail.lines
        ],
        "payments": [
            {
                "name": row.method_name, "amount": _cents(row.amount), "drawer": row.goes_to_drawer,
                "tendered": None if row.tendered_amount is None else _cents(row.tendered_amount),
                "change": _cents(row.change_amount), "credit": row.is_credit,
                # Uma divida recebida depois da venda diz quando.
                "at": format_created_at_v1(row.paid_at) if row in detail.later else "",
            }
            for row in detail.payments
        ],
        "voided": None if sale.status != "voided" else {
            "at": format_created_at_v1(sale.voided_at), "by": sale.voided_by_name or "", "reason": sale.void_reason,
        },
    }


def _discount_limit(session: Session, access: MenuAccess) -> int:
    """Em centesimos de percentagem. Quem tem Editar nao tem limite."""
    if ACTION_EDITAR in access.actions:
        return 10_000
    return _cents(settings.discount_limit(session, access.entity_id))


def _state(session: Session, access: MenuAccess) -> dict[str, Any]:
    entity_id = access.entity_id
    sold = sales.sold_quantities(session, entity_id)
    methods = [row for row in list_methods(session, entity_id) if row.is_active]
    running = campaigns.current_campaigns(session, entity_id)
    header, footer = settings.receipt_texts(session, entity_id)
    store_name, logo = settings.store_identity(session, entity_id)
    names = {
        kind: {row.id: row.name for row in catalog.list_items(session, entity_id, kind)} for kind in BOOK_LIST_KINDS
    }
    return {
        "can_sell": ACTION_CRIAR in access.actions,
        "can_void": ACTION_ELIMINAR in access.actions,
        "discount_limit": _discount_limit(session, access),
        "sell_without_stock": settings.allows_sale_without_stock(session, entity_id),
        "books": [
            {
                "number": row.number, "title": row.title, "price": _cents(row.price), "stock": row.stock_quantity,
                "sold": sold.get(row.id, 0), "cover": row.cover_path or "",
                "author": names["author"].get(row.author_id, ""),
                "publisher": names["publisher"].get(row.publisher_id, ""),
                "category": names["category"].get(row.category_id, ""),
                # O desconto da campanha, sem e com check-in, em centesimos de percentagem.
                "campaign": _cents(campaigns.best_discount(running, row.category_id, False)[0]),
                "campaign_guest": _cents(campaigns.best_discount(running, row.category_id, True)[0]),
                "codes": [code for code in (row.isbn, row.barcode) if code],
            }
            for row in catalog.list_products(session, entity_id) if row.is_active and row.price > 0
        ],
        "methods": [
            {"id": row.id, "name": row.name, "cash": row.gives_change}
            for row in methods if not row.is_credit
        ],
        "campaigns": [{"name": row.name, "offer": campaigns.describe(session, row)} for row in running],
        # Com pontos, a barra de cima mostra o check-in.
        "points": settings.points_rules(session, entity_id).enabled,
        # A forma de pagamento a credito, se estiver ativa.
        "credit": next(({"id": row.id, "name": row.name} for row in methods if row.is_credit), None),
        "receipt": {"entity": store_name, "logo": logo, "header": header, "footer": footer,
                    "printing": settings.prints_receipts(session, entity_id)},
        "cash": _cash_state(session, entity_id),
        "suggested_opening": _cents(cash_service.last_counted(session, entity_id)),
    }


# ###################################################################################
# (3) PAGINA
# ###################################################################################
def _prepare(session: Session, access: MenuAccess) -> None:
    if ensure_methods(session, access.entity_id):
        session.commit()


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def pos_page(request: Request) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        _prepare(session, access)
        menu = next(row for row in get_sidebar_menu_settings(session, access.entity_id) if row["key"] == MENU_KEY)
        return templates.TemplateResponse(
            request,
            "modules/bookstore/pos.html",
            {
                "title": menu["label"],
                "pos": {
                    "route": ROUTE,
                    # A venda por terminar fica no equipamento, separada por entidade e por pessoa.
                    "storage_key": f"{access.entity_id}:{access.user['id']}",
                    # As vendas em espera sao do equipamento: quem fecha a caixa ve as de toda a gente.
                    "held_key": str(access.entity_id),
                    "seller": access.user["full_name"],
                    "logo": settings.store_identity(session, access.entity_id)[1],
                    "denominations": cash_service.DENOMINATIONS,
                    "state": _state(session, access),
                },
            },
            headers=NO_STORE,
        )


# ###################################################################################
# (4) PEDIDOS DO ECRA
# ###################################################################################
def _reply(status_code: int = 200, **content: Any) -> Response:
    return JSONResponse({"ok": status_code == 200, **content}, status_code=status_code, headers=NO_STORE)


def _run(
    request: Request, operation: Callable[[Session, MenuAccess, Actor], dict[str, Any]] | None,
    needed: frozenset[str] = frozenset({ACTION_CRIAR}), with_state: bool = True,
) -> Response:
    """Valida o acesso, grava e devolve o estado. Sem operacao, so devolve o estado. Basta uma das acoes de needed.

    with_state=False: para um pedido que se repete de segundos a segundos e nao muda os livros nem a caixa.
    """
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            # O pedido e feito por JavaScript: a pagina de entrada, em HTML, passava por sucesso.
            if access.status_code == status.HTTP_302_FOUND:
                return _reply(401, error="A sessão terminou. Entre de novo para continuar.")
            return _reply(403, error=NO_ACCESS)
        result: dict[str, Any] = {}
        if operation is None:
            _prepare(session, access)
        else:
            if not needed & access.actions:
                return _reply(403, error=NO_PERMISSION)
            try:
                result = operation(session, access, Actor(access.user["id"], access.user["full_name"]))
                session.commit()
            except CatalogError as error:
                session.rollback()
                return _reply(409, error=str(error), **({"state": _state(session, access)} if with_state else {}))
        return _reply(**({"state": _state(session, access)} if with_state else {}), **result)


@router.get(f"{ROUTE}/estado", name=f"{MENU_KEY}_estado")
def pos_state(request: Request) -> Response:
    return _run(request, None)


def _customer(row: CustomerBody | None, store_id: int) -> CustomerInput | None:
    if row is None:
        return None
    buyer = None if row.member is None else Buyer(row.entity or store_id, row.member)
    return CustomerInput(buyer, row.name, row.phone)


def _payment(row: PaymentBody) -> PaymentInput:
    return PaymentInput(row.method, _euros(row.amount), None if row.tendered is None else _euros(row.tendered))


def _public_url(request: Request) -> str:
    return app_settings.APP_PUBLIC_URL or str(request.base_url).rstrip("/")


@router.post(f"{ROUTE}/venda", name=f"{MENU_KEY}_venda")
def pos_sale(request: Request, body: SaleBody) -> Response:
    def sell(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        sale = sales.register_sale(
            session, access.entity_id, str(body.request_id),
            [SaleLineInput(row.book, row.quantity, _euros(row.price), _euros(row.percent), _euros(row.campaign)) for row in body.lines],
            [_payment(row) for row in body.payments],
            actor, any_discount=ACTION_EDITAR in access.actions,
            customer=_customer(body.customer, access.entity_id),
            checkin_id=body.checkin, voucher_id=body.voucher,
        )
        return {"sale": _sale_state(sales.sale_detail(session, sale))}

    return _run(request, sell)


@router.post(f"{ROUTE}/checkin", name=f"{MENU_KEY}_checkin")
def pos_checkin(request: Request) -> Response:
    """Um codigo novo, para a pessoa ler. docs/specs/livraria-pontos-v1.md"""
    def create(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        row, token = points.create_checkin(session, access.entity_id, actor)
        code = segno.make_qr(f"{_public_url(request)}{checkin_url(token)}", error="m")
        return {"checkin": {
            "id": row.id, "seconds": int(points.QR_LIFE.total_seconds()),
            "image": code.svg_data_uri(scale=8, border=3, light="#fff"),
        }}

    return _run(request, create, with_state=False)


@router.get(f"{ROUTE}/checkin", name=f"{MENU_KEY}_checkin_estado")
def pos_checkin_status(request: Request, numero: int = Query(ge=1, le=999_999_999)) -> Response:
    """Se a pessoa ja confirmou, o que o ponto de venda mostra dela."""
    def read(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        entity_id = access.entity_id
        stage, row = points.checkin_status(session, entity_id, numero, actor.user_id)
        if row is None or row.member_id is None:
            return {"stage": stage}
        buyer = points.checkin_buyer(row)
        mine = points.wallet(session, entity_id, buyer)
        return {"stage": stage, "guest": {
            "id": row.id, "name": buyer_names(session, [buyer])[buyer],
            "points": mine.points, "due": _cents(credit.buyer_due(session, entity_id, buyer)),
            "vouchers": [
                {"id": voucher.id, "amount": _cents(voucher.amount), "minimum": _cents(voucher.minimum),
                 "until": voucher.expires_at.strftime("%d/%m/%Y")}
                for voucher in mine.vouchers
            ],
        }}

    return _run(request, read, with_state=False)


@router.get(f"{ROUTE}/vendas", name=f"{MENU_KEY}_vendas")
def pos_sales(request: Request, numero: int | None = Query(None, ge=1, le=999_999_999)) -> Response:
    """As ultimas vendas, ou a que tem este numero."""
    def read(session: Session, access: MenuAccess, _: Actor) -> dict[str, Any]:
        return {"sales": [_sale_state(row) for row in sales.find_sales(session, access.entity_id, numero)]}

    return _run(request, read, frozenset({ACTION_CRIAR, ACTION_ELIMINAR}))


@router.post(f"{ROUTE}/comprovativo", name=f"{MENU_KEY}_comprovativo")
def pos_receipt(request: Request, body: ReceiptBody) -> Response:
    """Envia o comprovativo por email. A venda ja esta gravada: se o envio falhar, nada muda nela."""
    prepared: list[EmailMessage] = []

    def prepare(session: Session, access: MenuAccess, _: Actor) -> dict[str, Any]:
        sale = sales.get_sale(session, access.entity_id, body.number)
        email = receipts.receipt_recipient(session, sale, body.email)
        prepared.append(receipts.build_receipt(session, sales.sale_detail(session, sale), email, _public_url(request)))
        return {"sent_to": receipts.mask_email(email)}

    reply = _run(request, prepare, with_state=False)
    # So depois de _run: o servidor de email pode demorar e a ligacao a base de dados ja esta livre.
    if reply.status_code == 200 and not receipts.send_receipt(prepared[0]):
        return _reply(502, error="O email não foi enviado. Tente outra vez.")
    return reply


@router.post(f"{ROUTE}/anular", name=f"{MENU_KEY}_anular")
def pos_void(request: Request, body: VoidBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        sale = sales.void_sale(session, access.entity_id, body.number, body.reason, body.returned, actor)
        return {"sale": _sale_state(sales.sale_detail(session, sale))}

    return _run(request, run, frozenset({ACTION_ELIMINAR}))


@router.post(f"{ROUTE}/clientes", name=f"{MENU_KEY}_clientes")
def pos_customers(request: Request, body: CustomerSearchBody) -> Response:
    """POST para o nome da pessoa nao ficar nos registos do servidor."""
    def read(session: Session, access: MenuAccess, _: Actor) -> dict[str, Any]:
        return {"customers": [
            {**({"entity": row.buyer.entity_id, "member": row.buyer.member_id} if row.buyer else {"member": None}),
             "place": row.place, "name": row.name, "phone": row.phone, "due": _cents(due)}
            for row, due in credit.find_customers(session, access.entity_id, body.text)
        ]}

    return _run(request, read)


@router.get(f"{ROUTE}/dividas", name=f"{MENU_KEY}_dividas")
def pos_debts(request: Request) -> Response:
    def read(session: Session, access: MenuAccess, _: Actor) -> dict[str, Any]:
        return {"debts": [
            {**_sale_state(row.detail), "phone": row.detail.sale.customer_phone or "",
             "customer_due": _cents(row.customer_due)}
            for row in credit.list_debts(session, access.entity_id)
        ]}

    return _run(request, read)


@router.post(f"{ROUTE}/receber", name=f"{MENU_KEY}_receber")
def pos_receive(request: Request, body: DebtBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        sale = credit.receive_debt(
            session, access.entity_id, body.number, _payment(body.payment), _euros(body.due), actor)
        return {"sale": _sale_state(sales.sale_detail(session, sale))}

    return _run(request, run)


@router.post(f"{ROUTE}/abrir", name=f"{MENU_KEY}_abrir")
def pos_open(request: Request, body: OpenBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.open_cash(session, access.entity_id, _euros(body.amount), actor)
        return {}

    return _run(request, run)


@router.post(f"{ROUTE}/movimento", name=f"{MENU_KEY}_movimento")
def pos_movement(request: Request, body: MovementBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.register_cash_movement(
            session, access.entity_id, body.kind, _euros(body.amount), body.notes, actor)
        return {}

    return _run(request, run)


@router.post(f"{ROUTE}/fechar", name=f"{MENU_KEY}_fechar")
def pos_close(request: Request, body: CloseBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash: BookstoreCashSession = cash_service.close_cash(
            session, access.entity_id, body.number, _euros(body.expected), body.pieces, body.notes, actor,
            _euros(body.delivered))
        return {"closed": {
            "delivered": body.delivered,
            "number": cash.number, "expected": _cents(cash.expected_amount), "counted": _cents(cash.counted_amount),
        }}

    return _run(request, run)


__all__ = ["MENU_KEY", "ROUTE", "router"]
