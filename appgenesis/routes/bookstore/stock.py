"""Ecra Compras e stock: compras a fornecedores, inventario e movimentos, cada um no seu separador.

Um so endereco para ver (GET) e gravar (POST). Com um erro, a pagina volta com o que a pessoa escreveu.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import sale_document
from appgenesis.modules.bookstore import purchases as purchase_service
from appgenesis.modules.bookstore import stock as service
from appgenesis.modules.bookstore.catalog import CatalogError, list_items, list_products
from appgenesis.modules.bookstore.purchases import HeaderInput, LineInput
from appgenesis.modules.bookstore.stock import Actor, CountInput
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import MenuAccess, open_menu, refuse
from appgenesis.routes.bookstore.values import cents, money, record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.services.system_fields import format_created_at_v1
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "livraria_compras"
ROUTE = MODULE_MENUS[MENU_KEY].route
PURCHASES_TAB, COUNT_TAB, MOVEMENTS_TAB = "compras", "inventario", "movimentos"
TABS = {PURCHASES_TAB: "Compras", COUNT_TAB: "Inventário", MOVEMENTS_TAB: "Movimentos"}
MOVEMENT_LABELS = {
    "purchase": "Compra", "purchase_void": "Compra anulada", "sale": "Venda", "void": "Venda anulada",
    "adjustment": "Acerto", "loss": "Perda", "gift": "Oferta",
}
# Os movimentos crescem com as vendas: mostram-se os ultimos; por livro ve-se o resto.
MOVEMENTS_LIMIT = 500
# Quatro campos por livro contado: o limite de origem (1000) so chegava a 250 livros.
MAX_FORM_FIELDS = 20000
# operacao: (separador, permissao, mensagem)
OPERATIONS = {
    "comprar": (PURCHASES_TAB, ACTION_CRIAR, "Compra registada."),
    "editar": (PURCHASES_TAB, ACTION_EDITAR, "Compra guardada."),
    "anular": (PURCHASES_TAB, ACTION_ELIMINAR, "Compra anulada."),
    "contar": (COUNT_TAB, ACTION_EDITAR, ""),
    "saida": (MOVEMENTS_TAB, ACTION_CRIAR, "Saída registada."),
}


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _decimal(value: Any, places: int = 2) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def _purchase_values(purchase: Any) -> dict[str, str]:
    return {
        "fornecedor": purchase.supplier_name,
        "data": purchase.purchased_on.isoformat(),
        "fatura": purchase.invoice_number or "",
        "notas": purchase.notes or "",
    }


def _purchase_detail(session: Session, purchase: Any) -> dict[str, Any]:
    lines = purchase_service.list_lines(session, purchase)
    return {
        "number": purchase.number,
        "lines": [
            {
                "title": product.title,
                "product": str(product.number),
                "product_active": product.is_active,
                "quantity": str(line.quantity),
                "cover_price": _decimal(line.cover_price),
                "discount": f"{line.discount_percent:f}".rstrip("0").rstrip(".").replace(".", ",") or "0",
                "unit_cost": money(line.unit_cost),
                "total": money(line.quantity * line.unit_cost),
            }
            for line, product in lines
        ],
        "created_by": purchase.created_by_name,
        "voided": purchase.voided_at is not None,
        "voided_at": format_created_at_v1(purchase.voided_at),
        "voided_by": purchase.voided_by_name,
        "void_reason": purchase.void_reason,
    }


def _purchases_context(
    session: Session, access: MenuAccess, editing: int | None, copying: int | None, typed: dict[str, Any] | None
) -> dict[str, Any]:
    rows = [
        {
            "key": purchase.number,
            "supplier": purchase.supplier_name,
            "date": purchase.purchased_on.strftime("%d/%m/%Y"),
            "invoice": purchase.invoice_number or "-",
            "quantity": quantity,
            "total": money(total),
            "voided": purchase.voided_at is not None,
        }
        for purchase, quantity, total in purchase_service.list_purchases(session, access.entity_id)
    ]
    context: dict[str, Any] = {
        "active_rows": [row for row in rows if not row["voided"]],
        "voided_rows": [row for row in rows if row["voided"]],
        "suppliers": sorted(
            {row["supplier"] for row in rows}
            | {item.name for item in list_items(session, access.entity_id, "supplier") if item.is_active},
            key=str.casefold,
        ),
        "today": purchase_service.today().isoformat(),
        "editing": None,
        "create_values": {},
        "create_lines": [],
    }
    numbers = {row["key"] for row in rows}
    if editing in numbers:
        purchase = purchase_service.get_purchase(session, access.entity_id, editing)
        context |= {
            "editing": editing,
            "edit_values": typed or _purchase_values(purchase),
            "detail": _purchase_detail(session, purchase),
        }
    elif typed:
        context |= {"create_values": typed, "create_lines": typed["lines"]}
    elif copying in numbers:
        purchase = purchase_service.get_purchase(session, access.entity_id, copying)
        context |= {
            "create_values": _purchase_values(purchase),
            "create_lines": _purchase_detail(session, purchase)["lines"],
        }
    return context


def _count_context(products: list[Any], typed: dict[str, Any] | None) -> dict[str, Any]:
    # Uma contagem feita sobre outro stock ja nao serve: o campo volta vazio.
    stock = {row.number: str(row.stock_quantity) for row in products}
    counted = {
        count.product_number: (count.counted, count.unit_cost)
        for count in (typed or {}).get("counts", [])
        if count.seen.strip() == stock.get(count.product_number)
    }
    return {
        "count_rows": [
            {
                "key": row.number,
                "label": row.title,
                "code": row.isbn or row.barcode or "-",
                "stock": row.stock_quantity,
                "average_cost": money(row.average_cost),
                "value": money(row.stock_quantity * row.average_cost),
                "needs_cost": not row.average_cost,
                "counted": counted.get(row.number, ("", ""))[0],
                "cost": counted.get(row.number, ("", ""))[1],
            }
            for row in products
            # Um livro inativo so se conta enquanto ainda tiver stock.
            if row.is_active or row.stock_quantity
        ],
        "count_reason": (typed or {}).get("motivo", ""),
        "stock_value": money(sum((cents(row.stock_quantity * row.average_cost) for row in products), 0)),
        "stock_total": sum(row.stock_quantity for row in products),
    }


def _movements_context(
    session: Session, access: MenuAccess, products: list[Any], book: int | None, typed: dict[str, Any] | None
) -> dict[str, Any]:
    rows = service.list_movements(session, access.entity_id, MOVEMENTS_LIMIT, book)
    return {
        "movement_rows": [
            {
                "date": format_created_at_v1(movement.created_at),
                "title": product.title,
                "kind": movement.kind,
                "kind_label": MOVEMENT_LABELS[movement.kind],
                "quantity": f"{movement.quantity:+d}".replace("-", "−"),
                "is_exit": movement.quantity < 0,
                "unit_cost": money(movement.unit_cost),
                "origin": " · ".join(
                    text for text in (
                        f"Compra {purchase}" if purchase else "", sale_document(sale) if sale else "", movement.reason or "",
                    ) if text
                ) or "-",
                "by": movement.created_by_name,
            }
            for movement, product, purchase, sale in rows
        ],
        "movements_cut": len(rows) == MOVEMENTS_LIMIT,
        "movements_limit": MOVEMENTS_LIMIT,
        "book": next((row for row in products if row.number == book), None),
        "exit_kinds": [(kind, MOVEMENT_LABELS[kind]) for kind in reversed(service.EXIT_KINDS)],
        "exit_values": typed or {},
        "books_with_stock": [row for row in products if row.stock_quantity > 0],
    }


# ###################################################################################
# (2) PAGINA
# ###################################################################################
def _page(
    request: Request,
    session: Session,
    access: MenuAccess,
    tab: str,
    *,
    editing: int | None = None,
    copying: int | None = None,
    book: int | None = None,
    typed: dict[str, Any] | None = None,
    error: str = "",
) -> Response:
    products = list_products(session, access.entity_id)
    context: dict[str, Any] = {
        **get_app_shell_context_v1(
            session,
            user_id=access.user["id"],
            entity_id=access.entity_id,
            menu_key=MENU_KEY,
            visible_menu_keys=access.visible_menu_keys,
        ),
        "route": ROUTE,
        "tabs": list(TABS.items()),
        "tab": tab,
        "can_create": ACTION_CRIAR in access.actions,
        "can_edit": ACTION_EDITAR in access.actions,
        "can_void": ACTION_ELIMINAR in access.actions,
        "books": [row for row in products if row.is_active],
        "price_text": _decimal,
        "stock_differences": service.stock_differences(session, access.entity_id),
        "error": error,
    }
    if tab == PURCHASES_TAB:
        context |= _purchases_context(session, access, editing, copying, typed)
    elif tab == COUNT_TAB:
        context |= _count_context(products, typed)
    else:
        context |= _movements_context(session, access, products, book, typed)
    return templates.TemplateResponse(
        request,
        "modules/bookstore/stock.html",
        context,
        status_code=422 if error else 200,
        headers={"Cache-Control": "no-store"},
    )


def _back(tab: str, **params: str) -> Response:
    return RedirectResponse(url=f"{ROUTE}?{urlencode({'tab': tab, **params})}", status_code=status.HTTP_303_SEE_OTHER)


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def stock_page(
    request: Request, tab: str = PURCHASES_TAB, editar: str = "", copiar: str = "", livro: str = ""
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        return _page(
            request, session, access, tab if tab in TABS else PURCHASES_TAB,
            editing=record_key(editar), copying=record_key(copiar), book=record_key(livro),
        )


# ###################################################################################
# (3) GRAVAR
# ###################################################################################
@router.post(
    ROUTE, response_class=HTMLResponse, name=f"{MENU_KEY}_gravar", form_limits={"max_fields": MAX_FORM_FIELDS}
)
def stock_save(
    request: Request,
    editar: str = "",
    operacao: str = Form(""),
    fornecedor: str = Form(""),
    data: str = Form(""),
    fatura: str = Form(""),
    notas: str = Form(""),
    livro: list[str] = Form([]),
    quantidade: list[str] = Form([]),
    preco_capa: list[str] = Form([]),
    desconto: list[str] = Form([]),
    visto: list[str] = Form([]),
    contado: list[str] = Form([]),
    custo: list[str] = Form([]),
    tipo: str = Form(""),
    motivo: str = Form(""),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        number = record_key(editar)
        if operacao not in OPERATIONS or (operacao in ("editar", "anular") and number is None):
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        tab, needed, success = OPERATIONS[operacao]
        if needed not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        columns = {
            "comprar": (livro, quantidade, preco_capa, desconto),
            "contar": (livro, visto, contado, custo),
            "saida": (livro, quantidade),
        }.get(operacao, ())
        if len({len(column) for column in columns}) > 1:
            return refuse(request, "O formulário chegou incompleto. Volte a abrir o ecrã.", status.HTTP_400_BAD_REQUEST)

        entity_id, actor = access.entity_id, Actor(access.user["id"], access.user["full_name"])
        header = HeaderInput(fornecedor, data, fatura, notas)
        typed: dict[str, Any] = {"fornecedor": fornecedor, "data": data, "fatura": fatura, "notas": notas}
        run: Callable[[], Any]
        if operacao == "comprar":
            # Uma linha toda vazia e uma linha que a pessoa nao chegou a usar.
            rows = [row for row in zip(*columns) if any(value.strip() for value in row)]
            typed["lines"] = [
                {"product": book, "quantity": quantity, "cover_price": price, "discount": discount}
                for book, quantity, price, discount in rows
            ]
            lines = [LineInput(record_key(row[0]), *row[1:]) for row in rows]
            run = lambda: purchase_service.register_purchase(session, entity_id, header, lines, actor)  # noqa: E731
        elif operacao == "editar":
            run = lambda: purchase_service.update_purchase(session, entity_id, number, header)  # noqa: E731
        elif operacao == "anular":
            run = lambda: purchase_service.void_purchase(session, entity_id, number, motivo, actor)  # noqa: E731
        elif operacao == "contar":
            counts = [CountInput(record_key(row[0]), *row[1:]) for row in zip(*columns)]
            typed = {"motivo": motivo, "counts": counts}
            run = lambda: service.register_count(session, entity_id, counts, motivo, actor)  # noqa: E731
        else:
            book, quantity = (livro[0], quantidade[0]) if livro else ("", "")
            typed = {"livro": book, "quantidade": quantity, "tipo": tipo, "motivo": motivo}
            run = lambda: service.register_exit(  # noqa: E731
                session, entity_id, record_key(book), tipo, quantity, motivo, actor)
        try:
            result = run()
            session.commit()
        except CatalogError as error:
            session.rollback()
            if operacao == "anular":
                return _back(tab, editar=str(number), error=str(error))
            if operacao == "editar" and str(error) == "Esta compra não existe.":
                return _back(tab, error=str(error))
            return _page(request, session, access, tab, editing=number, typed=typed, error=str(error))
        if operacao == "contar":
            success = "Contagem guardada: " + (
                "o stock já estava certo." if not result else f"{result} livro{'s' if result != 1 else ''} acertado"
                f"{'s' if result != 1 else ''}."
            )
        elif operacao == "anular" and result:
            success += f" Stock negativo até registar a compra certa: {', '.join(result[:3])}."
        return _back(tab, success=success)


__all__ = ["MENU_KEY", "router"]
