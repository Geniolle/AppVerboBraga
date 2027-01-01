"""Ecra Movimentos: entradas, saidas, inventario e historico, cada um no seu separador.

Um so endereco para ver (GET) e gravar (POST). Com um erro, a pagina volta com o que a pessoa escreveu.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import Department, SuppliesDocument
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.modules.supplies import stock as service
from appgenesis.modules.supplies.catalog import CatalogError, list_items, list_products
from appgenesis.modules.supplies.stock import Actor, CountInput, EntryInput, ExitInput, LineInput
from appgenesis.routes.bookstore.access import MenuAccess, open_menu, refuse
from appgenesis.routes.bookstore.values import money, record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.services.system_fields import format_created_at_v1
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "mercadorias_movimentos"
ROUTE = MODULE_MENUS[MENU_KEY].route
ENTRY_TAB, EXIT_TAB, COUNT_TAB, HISTORY_TAB = "entradas", "saidas", "inventario", "historico"
TABS = {ENTRY_TAB: "Entradas", EXIT_TAB: "Saídas", COUNT_TAB: "Inventário", HISTORY_TAB: "Histórico"}
# separador: (tipo de documento, plural, singular)
DOCUMENTS = {
    ENTRY_TAB: ("entry", "Entradas", "entrada"),
    EXIT_TAB: ("exit", "Saídas", "saída"),
    COUNT_TAB: ("count", "Contagens", "contagem"),
}
KIND_LABELS = {"entry": "Entrada", "exit": "Saída", "count": "Acerto", "void": "Anulação"}
DOCUMENT_LABELS = {"entry": "Entrada", "exit": "Saída", "count": "Contagem"}
ORIGINS = {"purchase": "Compra", "donation": "Doação"}
# Os registos crescem sempre: mostram-se os ultimos, e por produto ve-se o resto.
LIST_LIMIT = 500
# Tres campos por produto contado: o limite de origem (1000) so chegava a 330 produtos.
MAX_FORM_FIELDS = 20000


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _names(session: Session, entity_id: int) -> tuple[dict[int, str], dict[int, str]]:
    """Motivos e departamentos por id, ativos ou nao."""
    return (
        {item.id: item.name for item in list_items(session, entity_id, "exit_reason")},
        dict(session.execute(select(Department.id, Department.name).where(Department.entity_id == entity_id)).all()),
    )


def _signed(quantity: int) -> str:
    return f"{quantity:+d}".replace("-", "−")


def _about(document: SuppliesDocument, reasons: dict[int, str], departments: dict[int, str]) -> tuple[str, str]:
    """As duas colunas que mudam com o tipo: origem e fornecedor, motivo e departamento, ou motivo do acerto."""
    if document.kind == "entry":
        return ORIGINS[document.origin], document.supplier_name or "-"
    if document.kind == "exit":
        return reasons[document.reason_id], departments[document.department_id]
    return document.notes, document.created_by_name


def _documents_context(session: Session, access: MenuAccess, tab: str, editing: int | None) -> dict[str, Any]:
    kind, plural, singular = DOCUMENTS[tab]
    reasons, departments = _names(session, access.entity_id)
    lists = {
        name: service.list_documents(session, access.entity_id, kind, voided, LIST_LIMIT)
        for name, voided in (("active_rows", False), ("voided_rows", True))
    }
    lines = service.lines_by_document(
        session, access.entity_id, [document.id for rows in lists.values() for document in rows])

    def row(document: SuppliesDocument) -> dict[str, Any]:
        first, second = _about(document, reasons, departments)
        return {
            "key": document.number, "date": document.occurred_on.strftime("%d/%m/%Y"), "first": first, "second": second,
            "products": ", ".join(
                f"{product.name} ({_signed(line.quantity) if kind == 'count' else abs(line.quantity)})"
                for line, product in lines[document.id]),
            "total": money(document.total) if document.total is not None else "-",
        }

    context: dict[str, Any] = {
        "plural": plural, "singular": singular, "kind": kind, "editing": None, "list_limit": LIST_LIMIT,
        "list_cut": any(len(rows) == LIST_LIMIT for rows in lists.values()),
        **{name: [row(document) for document in rows] for name, rows in lists.items()},
    }
    if editing is not None:
        try:
            document = service.get_document(session, access.entity_id, kind, editing)
        except CatalogError:
            return context
        first, second = _about(document, reasons, departments)
        context |= {"editing": editing, "detail": {
            "date": document.occurred_on.strftime("%d/%m/%Y"), "first": first, "second": second,
            "total": money(document.total) if document.total is not None else "",
            "notes": document.notes or "", "created_by": document.created_by_name,
            "created_at": format_created_at_v1(document.created_at),
            "voided": document.voided_at is not None, "voided_by": document.voided_by_name,
            "voided_at": format_created_at_v1(document.voided_at), "void_reason": document.void_reason,
            "lines": [
                {
                    "name": product.name,
                    "quantity": _signed(line.quantity) if kind == "count" else str(abs(line.quantity)),
                    "expires": line.expires_on.strftime("%d/%m/%Y") if line.expires_on else "-",
                }
                for line, product in service.list_lines(session, document)
            ],
        }}
    return context


def _count_rows(products: list[Any], typed: dict[str, Any] | None) -> list[dict[str, Any]]:
    # Uma contagem feita sobre outro stock ja nao serve: o campo volta vazio.
    stock = {row.number: str(row.stock_quantity) for row in products}
    counted = {
        count.product_number: count.counted for count in (typed or {}).get("counts", [])
        if count.seen.strip() == stock.get(count.product_number)
    }
    return [
        {
            "key": row.number, "label": row.name, "image": row.image_path or "", "stock": row.stock_quantity,
            "counted": counted.get(row.number, ""),
        }
        for row in products if row.is_active
    ]


def _history_context(session: Session, access: MenuAccess, products: list[Any], number: int | None) -> dict[str, Any]:
    reasons, departments = _names(session, access.entity_id)
    rows = service.list_movements(session, access.entity_id, LIST_LIMIT, number)
    return {
        "history_rows": [
            {
                "date": format_created_at_v1(movement.created_at), "product": product.name,
                "kind": KIND_LABELS[movement.kind], "quantity": _signed(movement.quantity),
                "is_exit": movement.quantity < 0,
                "origin": " · ".join((
                    f"{DOCUMENT_LABELS[document.kind]} {document.number}",
                    document.void_reason if movement.kind == "void" else _about(document, reasons, departments)[0],
                    *([departments[document.department_id]] if document.department_id else []),
                )),
                "by": document.voided_by_name if movement.kind == "void" else document.created_by_name,
            }
            for movement, product, document in rows
        ],
        "history_cut": len(rows) == LIST_LIMIT,
        "list_limit": LIST_LIMIT,
        "product": number if any(row.number == number for row in products) else None,
        "all_products": products,
    }


# ###################################################################################
# (2) PAGINA
# ###################################################################################
def _page(
    request: Request, session: Session, access: MenuAccess, tab: str, *, editing: int | None = None,
    product: int | None = None, typed: dict[str, Any] | None = None, error: str = "",
) -> Response:
    products = list_products(session, access.entity_id)
    context: dict[str, Any] = {
        **get_app_shell_context_v1(
            session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=MENU_KEY,
            visible_menu_keys=access.visible_menu_keys,
        ),
        "route": ROUTE,
        "tabs": list(TABS.items()),
        "tab": tab,
        "can_create": ACTION_CRIAR in access.actions,
        "can_count": ACTION_EDITAR in access.actions,
        "can_void": ACTION_ELIMINAR in access.actions,
        "products": [row for row in products if row.is_active and (tab != EXIT_TAB or row.stock_quantity)],
        "stock_differences": service.stock_differences(session, access.entity_id),
        "today": service.today().isoformat(),
        "request_key": (typed or {}).get("pedido") or uuid4().hex,
        "values": typed or {},
        "error": error,
    }
    if tab == HISTORY_TAB:
        context |= _history_context(session, access, products, product)
    else:
        context |= _documents_context(session, access, tab, editing)
    if tab == EXIT_TAB:
        context |= {
            "reasons": [
                (item.id, item.name) for item in list_items(session, access.entity_id, "exit_reason") if item.is_active],
            "departments": [(row.id, row.name) for row in service.list_departments(session, access.entity_id)],
        }
    elif tab == COUNT_TAB:
        context["count_rows"] = _count_rows(products, typed)
    return templates.TemplateResponse(
        request, "modules/supplies/movements.html", context, status_code=422 if error else 200,
        headers={"Cache-Control": "no-store"},
    )


def _back(tab: str, **params: str) -> Response:
    return RedirectResponse(url=f"{ROUTE}?{urlencode({'tab': tab, **params})}", status_code=status.HTTP_303_SEE_OTHER)


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def movements_page(request: Request, tab: str = ENTRY_TAB, editar: str = "", produto: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        return _page(
            request, session, access, tab if tab in TABS else ENTRY_TAB, editing=record_key(editar),
            product=record_key(produto),
        )


# ###################################################################################
# (3) GRAVAR
# ###################################################################################
@router.post(
    ROUTE, response_class=HTMLResponse, name=f"{MENU_KEY}_gravar", form_limits={"max_fields": MAX_FORM_FIELDS}
)
def movements_save(
    request: Request,
    tab: str = "",
    editar: str = "",
    operacao: str = Form("registar"),
    pedido: str = Form(""),
    data: str = Form(""),
    origem: str = Form(""),
    fornecedor: str = Form(""),
    valor: str = Form(""),
    motivo: str = Form(""),
    departamento: str = Form(""),
    notas: str = Form(""),
    produto: list[str] = Form([]),
    quantidade: list[str] = Form([]),
    validade: list[str] = Form([]),
    visto: list[str] = Form([]),
    contado: list[str] = Form([]),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        number, voiding = record_key(editar), operacao == "anular"
        if tab not in DOCUMENTS or operacao not in ("registar", "anular") or (voiding and number is None):
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        needed = ACTION_ELIMINAR if voiding else ACTION_EDITAR if tab == COUNT_TAB else ACTION_CRIAR
        if needed not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        columns = {
            ENTRY_TAB: (produto, quantidade, validade), EXIT_TAB: (produto, quantidade),
            COUNT_TAB: (produto, visto, contado),
        }[tab]
        if len({len(column) for column in columns}) > 1:
            return refuse(request, "O formulário chegou incompleto. Volte a abrir o ecrã.", status.HTTP_400_BAD_REQUEST)

        entity_id, actor = access.entity_id, Actor(access.user["id"], access.user["full_name"])
        kind, _, singular = DOCUMENTS[tab]
        # Uma linha toda vazia e uma linha que a pessoa nao chegou a usar.
        rows = [row for row in zip(*columns) if any(value.strip() for value in row)]
        typed: dict[str, Any] = {
            "pedido": pedido, "data": data, "origem": origem, "fornecedor": fornecedor, "valor": valor,
            "motivo": motivo, "departamento": departamento, "notas": notas,
        }
        run: Callable[[], Any]
        if voiding:
            run = lambda: service.void_document(session, entity_id, kind, number, motivo, actor)  # noqa: E731
        elif tab == COUNT_TAB:
            typed["counts"] = [CountInput(record_key(row[0]), *row[1:]) for row in rows]
            run = lambda: service.register_count(  # noqa: E731
                session, entity_id, pedido, typed["counts"], motivo, actor)
        else:
            typed["lines"] = [dict(zip(("product", "quantity", "expires"), row)) for row in rows]
            lines = [LineInput(record_key(row[0]), *row[1:]) for row in rows]
            if tab == ENTRY_TAB:
                entry = EntryInput(origem, data, fornecedor, valor, notas)
                run = lambda: service.register_entry(session, entity_id, pedido, entry, lines, actor)  # noqa: E731
            else:
                leaving = ExitInput(motivo, departamento, data, notas)
                run = lambda: service.register_exit(session, entity_id, pedido, leaving, lines, actor)  # noqa: E731
        try:
            result = run()
            session.commit()
        except CatalogError as error:
            session.rollback()
            if voiding:
                return _back(tab, editar=str(number), error=str(error))
            return _page(request, session, access, tab, typed=typed, error=str(error))
        if voiding:
            return _back(tab, success=f"{singular.capitalize()} anulada. O stock foi reposto.")
        if tab == COUNT_TAB:
            plural = "s" if result != 1 else ""
            return _back(tab, success="Contagem guardada: " + (
                f"{result} produto{plural} acertado{plural}." if result else "o stock já estava certo."))
        return _back(tab, success=f"{singular.capitalize()} registada.")


__all__ = ["MENU_KEY", "ROUTE", "router"]
