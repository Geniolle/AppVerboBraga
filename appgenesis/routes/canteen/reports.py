"""Ecra Relatorios: vendas, artigos, ofertas, clientes, stock e dividas, no ecra ou em Excel. So leitura: basta Exibir."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request, status
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import Entity
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.reports_excel import MEDIA_TYPE, build_workbook
from appgenesis.modules.canteen import reports as service
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import open_menu, refuse
from appgenesis.routes.bookstore.values import money
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "cantina_relatorios"
ROUTE = MODULE_MENUS[MENU_KEY].route
SALES_TAB, PRODUCTS_TAB, GIFTS_TAB = "vendas", "artigos", "ofertas"
CUSTOMERS_TAB, STOCK_TAB, DEBTS_TAB = "clientes", "stock", "dividas"
TABS = {
    SALES_TAB: "Vendas", PRODUCTS_TAB: "Artigos", GIFTS_TAB: "Ofertas", CUSTOMERS_TAB: "Clientes", STOCK_TAB: "Stock",
    DEBTS_TAB: "Dívidas",
}
PERIOD_TABS = (SALES_TAB, PRODUCTS_TAB, GIFTS_TAB, CUSTOMERS_TAB)
# A escolha de cada separador: (nome, opcoes, a que vem escolhida).
CHOICES = {
    PRODUCTS_TAB: ("Agrupar por", service.GROUPS, service.BY_PRODUCT),
    STOCK_TAB: ("Mostrar", service.STOCK_FILTERS, service.ALL_STOCK),
}
NO_CHOICE: tuple[str, dict[str, str], str] = ("", {}, "")


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _shown(kind: str, value: Any) -> str:
    if value is None:
        return "-"
    if kind == service.DAY:
        return value.strftime("%d/%m/%Y")
    if kind == service.MONEY:
        return money(value).replace("-", "−")
    if kind == service.PERCENT:
        return f"{value} %".replace(".", ",").replace("-", "−")
    return f"{value:,}".replace(",", " ").replace("-", "−") if kind == service.NUMBER else str(value)


def _shortcuts(params: dict[str, str]) -> list[dict[str, Any]]:
    """Os periodos mais pedidos, a um toque."""
    today = service.today()
    month = today.replace(day=1)
    before = month - timedelta(days=1)
    return [
        {
            "label": label, "active": (params["de"], params["ate"]) == (first.isoformat(), last.isoformat()),
            "href": f"{ROUTE}?{urlencode({**params, 'de': first.isoformat(), 'ate': last.isoformat()})}",
        }
        for label, first, last in (
            ("Este mês", month, today), ("Mês passado", before.replace(day=1), before),
            ("Este ano", today.replace(month=1, day=1), today),
        )
    ]


# ###################################################################################
# (2) RELATORIO PEDIDO
# ###################################################################################
def _build(
    session: Session, entity_id: int, tab: str, choice: str, first: str, last: str
) -> tuple[service.Report, dict[str, str]]:
    """O relatorio e os parametros que o voltam a abrir."""
    if tab == DEBTS_TAB:
        return service.debts_report(session, entity_id), {"tab": tab}
    if tab == STOCK_TAB:
        return service.stock_report(session, entity_id, choice), {"tab": tab, "ver": choice}
    period = service.parse_period(first, last)
    params = {"tab": tab, "de": period.first.isoformat(), "ate": period.last.isoformat()}
    if tab == SALES_TAB:
        return service.sales_report(session, entity_id, period), params
    if tab == CUSTOMERS_TAB:
        return service.customers_report(session, entity_id, period), params
    if tab == GIFTS_TAB:
        return service.gifts_report(session, entity_id, period), params
    return service.products_report(session, entity_id, period, choice), {**params, "ver": choice}


def _choice(tab: str, value: str) -> str:
    _, options, usual = CHOICES.get(tab, NO_CHOICE)
    return value if value in options else usual


# ###################################################################################
# (3) PAGINA
# ###################################################################################
@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def reports_page(request: Request, tab: str = SALES_TAB, ver: str = "", de: str = "", ate: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        if tab not in TABS:
            return refuse(request, "Este relatório não existe.", status.HTTP_404_NOT_FOUND)
        choice, error, report = _choice(tab, ver), "", None
        params = {"tab": tab, "de": de, "ate": ate, **({"ver": choice} if choice else {})}
        try:
            report, params = _build(session, access.entity_id, tab, choice, de, ate)
        except CatalogError as problem:
            error = str(problem)
        label, options, _ = CHOICES.get(tab, NO_CHOICE)
        return templates.TemplateResponse(
            request,
            "modules/canteen/reports.html",
            {
                **get_app_shell_context_v1(
                    session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=MENU_KEY,
                    visible_menu_keys=access.visible_menu_keys,
                ),
                "route": ROUTE,
                "tabs": list(TABS.items()),
                "tab": tab,
                "title": TABS[tab],
                "error": error,
                "report": report,
                "rows": [
                    [_shown(column.kind, value) for column, value in zip(report.columns, row)] for row in report.rows
                ] if report else [],
                "summary": [(name, _shown(kind, value)) for name, kind, value in report.summary] if report else [],
                "params": params,
                "has_period": tab in PERIOD_TABS,
                "shortcuts": _shortcuts(params) if tab in PERIOD_TABS else [],
                "choice_label": label,
                "choices": list(options.items()),
                "excel_href": f"{ROUTE}/excel?{urlencode(params)}",
            },
            status_code=422 if error else 200,
            headers={"Cache-Control": "no-store"},
        )


# ###################################################################################
# (4) EXCEL
# ###################################################################################
@router.get(f"{ROUTE}/excel", name=f"{MENU_KEY}_excel")
@cached_request
def reports_excel(request: Request, tab: str = SALES_TAB, ver: str = "", de: str = "", ate: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        if tab not in TABS:
            return refuse(request, "Este relatório não existe.", status.HTTP_404_NOT_FOUND)
        choice, today = _choice(tab, ver), service.today()
        try:
            report, params = _build(session, access.entity_id, tab, choice, de, ate)
        except CatalogError as problem:
            return refuse(request, str(problem), 422)
        about = [("Entidade", session.get(Entity, access.entity_id).name), ("Relatório", TABS[tab])]
        if tab in PERIOD_TABS:
            period = service.parse_period(params["de"], params["ate"])
            about.append(("Período", f"{period.first:%d/%m/%Y} a {period.last:%d/%m/%Y}"))
            days = f"{params['de']}-a-{params['ate']}"
        else:
            days = today.isoformat()
        if tab in CHOICES:
            label, options, _ = CHOICES[tab]
            about.append((label, options[choice]))
        about.append(("Feito em", f"{today:%d/%m/%Y}"))
        return Response(
            build_workbook(report, TABS[tab], about),
            media_type=MEDIA_TYPE,
            headers={
                "Content-Disposition": f'attachment; filename="cantina-{tab}-{days}.xlsx"',
                "Cache-Control": "no-store",
            },
        )


__all__ = ["MENU_KEY", "ROUTE", "router"]
