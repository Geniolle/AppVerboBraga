"""Ecra Relatorios: stock atual, movimentos do periodo e falta comprar, no ecra ou em Excel. Basta Exibir."""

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
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.modules.supplies import reports as service
from appgenesis.routes.bookstore.access import open_menu, refuse
from appgenesis.routes.bookstore.values import money
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "mercadorias_relatorios"
ROUTE = MODULE_MENUS[MENU_KEY].route
STOCK_TAB, MOVEMENTS_TAB, MISSING_TAB = "stock", "movimentos", "falta-comprar"
TABS = {STOCK_TAB: "Stock atual", MOVEMENTS_TAB: "Movimentos", MISSING_TAB: "Falta comprar"}
EMPTY = {
    STOCK_TAB: "Sem produtos ativos.", MOVEMENTS_TAB: "Sem movimentos neste período.",
    MISSING_TAB: "Nenhum produto abaixo do mínimo.",
}


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _shown(kind: str, value: Any) -> str:
    if kind == service.MONEY:
        return money(value)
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
    session: Session, entity_id: int, tab: str, group: str, first: str, last: str
) -> tuple[service.Report, dict[str, str]]:
    """O relatorio e os parametros que o voltam a abrir."""
    if tab == STOCK_TAB:
        return service.stock_report(session, entity_id), {"tab": tab}
    if tab == MISSING_TAB:
        return service.missing_report(session, entity_id), {"tab": tab}
    period = service.parse_period(first, last)
    return service.movements_report(session, entity_id, period, group), {
        "tab": tab, "de": period.first.isoformat(), "ate": period.last.isoformat(), "ver": group}


def _group(value: str) -> str:
    return value if value in service.GROUPS else service.BY_PRODUCT


# ###################################################################################
# (3) PAGINA
# ###################################################################################
@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def reports_page(request: Request, tab: str = STOCK_TAB, ver: str = "", de: str = "", ate: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        if tab not in TABS:
            return refuse(request, "Este relatório não existe.", status.HTTP_404_NOT_FOUND)
        error, report, params = "", None, {"tab": tab, "de": de, "ate": ate, "ver": _group(ver)}
        try:
            report, params = _build(session, access.entity_id, tab, _group(ver), de, ate)
        except CatalogError as problem:
            error = str(problem)
        return templates.TemplateResponse(
            request,
            "modules/supplies/reports.html",
            {
                **get_app_shell_context_v1(
                    session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=MENU_KEY,
                    visible_menu_keys=access.visible_menu_keys,
                ),
                "route": ROUTE,
                "tabs": list(TABS.items()),
                "tab": tab,
                "title": TABS[tab],
                "empty": EMPTY[tab],
                "error": error,
                "report": report,
                "rows": [
                    [_shown(column.kind, value) for column, value in zip(report.columns, row)] for row in report.rows
                ] if report else [],
                "summary": [(name, _shown(kind, value)) for name, kind, value in report.summary] if report else [],
                "params": params,
                "has_period": tab == MOVEMENTS_TAB,
                "shortcuts": _shortcuts(params) if tab == MOVEMENTS_TAB else [],
                "groups": list(service.GROUPS.items()),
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
def reports_excel(request: Request, tab: str = STOCK_TAB, ver: str = "", de: str = "", ate: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        if tab not in TABS:
            return refuse(request, "Este relatório não existe.", status.HTTP_404_NOT_FOUND)
        try:
            report, params = _build(session, access.entity_id, tab, _group(ver), de, ate)
        except CatalogError as problem:
            return refuse(request, str(problem), 422)
        today = service.today()
        about = [("Entidade", session.get(Entity, access.entity_id).name), ("Relatório", TABS[tab])]
        days = today.isoformat()
        if tab == MOVEMENTS_TAB:
            period = service.parse_period(params["de"], params["ate"])
            about += [
                ("Período", f"{period.first:%d/%m/%Y} a {period.last:%d/%m/%Y}"),
                ("Agrupar por", service.GROUPS[params["ver"]]),
            ]
            days = f"{params['de']}-a-{params['ate']}"
        about.append(("Feito em", f"{today:%d/%m/%Y}"))
        return Response(
            build_workbook(report, TABS[tab], about),
            media_type=MEDIA_TYPE,
            headers={
                "Content-Disposition": f'attachment; filename="mercadorias-{tab}-{days}.xlsx"',
                "Cache-Control": "no-store",
            },
        )


__all__ = ["MENU_KEY", "ROUTE", "router"]
