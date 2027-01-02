"""Ecra Produtos: produtos, categorias, motivos de saida e definicoes, cada um no seu separador.

Um so endereco para ver (GET) e gravar (POST). Com um erro, a pagina volta com o que a pessoa escreveu.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import SuppliesProduct
from appgenesis.modules.bookstore.covers import MAX_MB, delete_cover, store_cover
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.modules.supplies import catalog as service
from appgenesis.modules.supplies.catalog import CatalogError, ProductInput
from appgenesis.modules.supplies.stock import list_departments
from appgenesis.routes.bookstore.access import MenuAccess, open_menu, refuse
from appgenesis.routes.bookstore.values import record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "mercadorias_produtos"
ROUTE = MODULE_MENUS[MENU_KEY].route
PRODUCTS_TAB, SETTINGS_TAB = "produtos", "definicoes"
# separador: (tipo em supplies_lists, plural, singular, se e feminino)
LISTS: dict[str, tuple[str, str, str, bool]] = {
    PRODUCTS_TAB: ("", "Produtos", "produto", False),
    "categorias": ("category", "Categorias", "categoria", True),
    "motivos": ("exit_reason", "Motivos de saída", "motivo de saída", False),
}
TABS = [*((key, plural) for key, (_, plural, _, _) in LISTS.items()), (SETTINGS_TAB, "Definições")]
ACTIVE, INACTIVE = "ativo", "inativo"


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def availability(row: SuppliesProduct) -> tuple[str, str]:
    if row.stock_quantity <= 0:
        return "out", "Sem stock"
    if row.stock_quantity < row.min_stock:
        return "low", "Repor"
    return "ok", "Disponível"


def _products_context(session: Session, access: MenuAccess, editing: int | None) -> dict[str, Any]:
    categories = service.list_items(session, access.entity_id, "category")
    names = {item.id: item.name for item in categories}
    products = service.list_products(session, access.entity_id)
    rows = []
    for row in products:
        state, label = availability(row)
        rows.append({
            "key": row.number, "label": row.name, "category": names[row.category_id], "image": row.image_path or "",
            "stock": row.stock_quantity, "min_stock": row.min_stock or "-", "availability": state,
            "availability_label": label, "is_active": row.is_active,
        })
    product = next((row for row in products if row.number == editing), None)
    return {
        "rows": rows,
        "current": {
            "nome": product.name, "categoria": str(product.category_id), "stock_minimo": str(product.min_stock),
            "estado": ACTIVE if product.is_active else INACTIVE,
        } if product else None,
        "image": (product.image_path or "") if product else "",
        # Uma categoria inativa so aparece no produto que ja a tem.
        "categories": [
            item for item in categories if item.is_active or (product is not None and item.id == product.category_id)
        ],
    }


def _items_context(session: Session, access: MenuAccess, kind: str, editing: int | None) -> dict[str, Any]:
    items = service.list_items(session, access.entity_id, kind)
    item = next((item for item in items if item.id == editing), None)
    return {
        "rows": [{"key": item.id, "label": item.name, "is_active": item.is_active} for item in items],
        "current": {"nome": item.name, "estado": ACTIVE if item.is_active else INACTIVE} if item else None,
    }


# ###################################################################################
# (2) PAGINA
# ###################################################################################
def _page(
    request: Request, session: Session, access: MenuAccess, tab: str, editing: int | None, *,
    typed: dict[str, str] | None = None, error: str = "",
) -> Response:
    context: dict[str, Any] = {
        **get_app_shell_context_v1(
            session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=MENU_KEY,
            visible_menu_keys=access.visible_menu_keys,
        ),
        "route": ROUTE,
        "tabs": TABS,
        "tab": tab,
        "can_create": ACTION_CRIAR in access.actions,
        "can_edit": ACTION_EDITAR in access.actions,
        "can_delete": ACTION_ELIMINAR in access.actions,
        "image_max_mb": MAX_MB,
        "error": error,
    }
    if tab == SETTINGS_TAB:
        defaults = service.scan_defaults(session, access.entity_id)
        context["settings_values"] = typed or {
            "dias_aviso": str(service.expiry_warning_days(session, access.entity_id)),
            "origem": defaults.origin, "motivo": str(defaults.reason_id or ""),
            "departamento": str(defaults.department_id or ""),
        }
        context["scan_choices"] = [
            ("origem", "Origem de uma entrada", [("donation", "Doação"), ("purchase", "Compra")], False),
            ("motivo", "Motivo de uma saída", [
                (str(row.id), row.name)
                for row in service.list_items(session, access.entity_id, "exit_reason") if row.is_active], True),
            ("departamento", "Departamento de uma saída", [
                (str(row.id), row.name) for row in list_departments(session, access.entity_id)], True),
        ]
    else:
        kind, plural, singular, feminine = LISTS[tab]
        context |= {"plural": plural, "singular": singular, "feminine": feminine, "products": not kind}
        context |= _items_context(session, access, kind, editing) if kind else _products_context(
            session, access, editing)
        rows, current = context.pop("rows"), context.pop("current")
        if error and editing is not None and current is None:
            return _back(tab, error=error)  # alguem eliminou o registo entretanto: ja nao ha formulario
        context |= {
            "active_rows": [row for row in rows if row["is_active"]],
            "inactive_rows": [row for row in rows if not row["is_active"]],
            "editing": editing if current else None,
            "edit_values": (typed or current) if current else {},
            "create_values": typed if typed and editing is None else {},
        }
    return templates.TemplateResponse(
        request, "modules/supplies/products.html", context, status_code=422 if error else 200,
        headers={"Cache-Control": "no-store"},
    )


def _back(tab: str, **message: str) -> Response:
    return RedirectResponse(url=f"{ROUTE}?{urlencode({'tab': tab, **message})}", status_code=status.HTTP_303_SEE_OTHER)


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def products_page(request: Request, tab: str = PRODUCTS_TAB, editar: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        return _page(request, session, access, tab if tab in dict(TABS) else PRODUCTS_TAB, record_key(editar))


# ###################################################################################
# (3) GRAVAR E ELIMINAR
# ###################################################################################
def _save(
    session: Session, entity_id: int, tab: str, key: int | None, typed: dict[str, str], image: UploadFile | None,
    remove_image: bool,
) -> None:
    """Grava e faz commit. Um ficheiro so fica no disco se a base de dados ficar com ele."""
    is_active = typed["estado"] != INACTIVE
    kind = LISTS[tab][0]
    if kind:
        service.save_item(session, entity_id, kind, typed["nome"], is_active, key)
        session.commit()
        return
    product = service.save_product(
        session, entity_id, ProductInput(typed["nome"], typed["categoria"], typed["stock_minimo"], is_active), key)
    old_image, new_image = product.image_path, ""
    if image is not None and image.filename:
        new_image = store_cover(image.file, "A foto")
        product.image_path = new_image
    elif remove_image:
        product.image_path = None
    try:
        session.commit()
    except Exception:
        delete_cover(new_image)
        raise
    if old_image != product.image_path:
        delete_cover(old_image)


def _delete(session: Session, entity_id: int, tab: str, key: int) -> None:
    kind = LISTS[tab][0]
    if kind:
        service.delete_item(session, entity_id, kind, key)
        session.commit()
    else:
        image = service.delete_product(session, entity_id, key)
        session.commit()
        delete_cover(image)


@router.post(ROUTE, response_class=HTMLResponse, name=f"{MENU_KEY}_gravar")
def products_save(
    request: Request,
    tab: str = PRODUCTS_TAB,
    editar: str = "",
    operacao: str = Form("guardar"),
    nome: str = Form(""),
    categoria: str = Form(""),
    stock_minimo: str = Form(""),
    estado: str = Form(ACTIVE),
    dias_aviso: str = Form(""),
    origem: str = Form("donation"),
    motivo: str = Form(""),
    departamento: str = Form(""),
    foto: UploadFile | None = File(None),
    retirar_foto: str = Form(""),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        key, deleting, settings = record_key(editar), operacao == "eliminar", tab == SETTINGS_TAB
        needed = ACTION_EDITAR if settings else (
            ACTION_ELIMINAR if deleting else ACTION_EDITAR if editar else ACTION_CRIAR)
        if needed not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        if tab not in dict(TABS) or ((editar or deleting) and key is None):
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        typed = {
            "dias_aviso": dias_aviso, "origem": origem, "motivo": motivo, "departamento": departamento,
        } if settings else {
            "nome": nome, "categoria": categoria, "stock_minimo": stock_minimo, "estado": estado}
        try:
            if settings:
                service.save_settings(session, access.entity_id, dias_aviso, origem, motivo, departamento)
                session.commit()
            elif deleting:
                _delete(session, access.entity_id, tab, key)
            else:
                _save(session, access.entity_id, tab, key, typed, foto, bool(retirar_foto))
        except CatalogError as error:
            session.rollback()
            if deleting:
                return _back(tab, error=str(error))
            return _page(request, session, access, tab, key, typed=typed, error=str(error))
        if settings:
            return _back(tab, success="Definições guardadas.")
        _, _, singular, feminine = LISTS[tab]
        return _back(
            tab, success=f"{singular.capitalize()} {'eliminad' if deleting else 'guardad'}{'a' if feminine else 'o'}.")


__all__ = ["MENU_KEY", "ROUTE", "availability", "router"]
