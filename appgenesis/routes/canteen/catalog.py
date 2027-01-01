"""Ecra Catalogo da Cantina: artigos, menus combinados e listas, cada um no seu separador.

Um so endereco para ver (GET) e gravar (POST). Com um erro, a pagina volta com o que a pessoa escreveu.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import CanteenProduct
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.covers import MAX_MB, delete_cover, store_cover
from appgenesis.modules.canteen import catalog as service
from appgenesis.modules.canteen.catalog import PackItemInput, ProductInput
from appgenesis.modules.canteen.settings import read_settings
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import MenuAccess, menu_actions, open_menu, refuse
from appgenesis.routes.bookstore.values import money, record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "cantina_catalogo"
ROUTE = MODULE_MENUS[MENU_KEY].route
PRODUCTS_TAB, PACKS_TAB = "artigos", "menus"
# separador: (tipo em canteen_lists, plural, singular, se e feminino)
TABS: dict[str, tuple[str, str, str, bool]] = {
    PRODUCTS_TAB: ("", "Artigos", "artigo", False),
    PACKS_TAB: ("", "Combos", "combo", False),
    "categorias": ("category", "Categorias", "categoria", True),
    "marcas": ("brand", "Marcas", "marca", True),
    "grupos": ("group", "Grupos", "grupo", False),
    "fornecedores": ("supplier", "Fornecedores", "fornecedor", False),
    "motivos": ("gift_reason", "Motivos de oferta", "motivo de oferta", False),
}
ACTIVE, INACTIVE = "ativo", "inativo"
IMPORT_ROUTE = f"{ROUTE}/importar"
PURCHASES_MENU_KEY = "cantina_compras"
TAB_LINKS = [(key, label) for key, (_, label, _, _) in TABS.items()]


def can_import(session: Session, access: MenuAccess) -> bool:
    """A importacao cria artigos e compras: precisa de Criar nos dois menus."""
    return ACTION_CRIAR in access.actions and ACTION_CRIAR in menu_actions(session, access, PURCHASES_MENU_KEY)


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _availability(row: CanteenProduct) -> tuple[str, str]:
    if row.stock_quantity <= 0:
        return "out", "Sem stock"
    if row.stock_quantity <= row.min_stock:
        return "low", "Repor"
    return "ok", "Disponível"


def _cost(value: Decimal | None) -> str:
    return "-" if value is None else money(value)


def _pack_stock(contents: list[tuple[CanteenProduct, int]]) -> int:
    """Quantos menus se fazem com o que ha."""
    return max(0, min((product.stock_quantity // quantity for product, quantity in contents), default=0))


def _product_row(
    row: CanteenProduct, names: dict[int, str], contents: list[tuple[CanteenProduct, int]]
) -> dict[str, Any]:
    availability, availability_label = _availability(row)
    if row.is_pack:
        possible = _pack_stock(contents)
        availability, availability_label = ("ok", "Disponível") if possible else ("out", "Sem stock")
    return {
        "key": row.number,
        "label": row.title,
        "detail": " + ".join(f"{quantity} × {product.title}" for product, quantity in contents) if row.is_pack
        else " ".join(
            text for text in ("" if row.is_final else "Matéria-prima ·", names.get(row.brand_id, ""), row.size) if text
        ) or "-",
        "category": names.get(row.category_id, "-"),
        "cover": row.image_path or "",
        "price": money(row.price),
        "average_cost": _cost(service.pack_cost(contents) if row.is_pack else row.average_cost),
        "stock": possible if row.is_pack else row.stock_quantity,
        "availability": availability,
        "availability_label": availability_label,
        "is_active": row.is_active,
    }


def _price_text(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",")


def _product_form(row: CanteenProduct, contents: list[tuple[CanteenProduct, int]]) -> dict[str, Any]:
    return {
        "nome": row.title,
        "categoria": str(row.category_id or ""),
        "marca": str(row.brand_id or ""),
        "grupo": str(row.group_id or ""),
        "peso": row.size or "",
        "codigo_barras": row.barcode or "",
        "preco": _price_text(row.price),
        "stock_minimo": str(row.min_stock),
        "produto_final": "sim" if row.is_final else "nao",
        "estado": ACTIVE if row.is_active else INACTIVE,
        "artigos": [{"product": str(product.number), "quantity": str(quantity)} for product, quantity in contents],
    }


def _price_hint(
    row: CanteenProduct, contents: list[tuple[CanteenProduct, int]], margin: Decimal | None
) -> str:
    """O custo e, com a margem das definicoes, o preco sugerido. Num menu, tambem o valor dos artigos avulsos."""
    cost = service.pack_cost(contents) if row.is_pack else row.average_cost
    parts = [f"Custo: {money(cost)}." if cost is not None else "Custo desconhecido."]
    suggested = service.suggested_price(cost, margin)
    if suggested is not None:
        parts.append(f"Preço sugerido com {f'{margin.normalize():f}'.replace('.', ',')} % de margem: {money(suggested)}.")
    if row.is_pack:
        apart = sum((product.price * quantity for product, quantity in contents), Decimal("0"))
        parts.append(f"Avulso: {money(apart)}.")
    return " ".join(parts)


# ###################################################################################
# (2) PAGINA
# ###################################################################################
def _catalog_context(
    session: Session, access: MenuAccess, tab: str, editing: int | None
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any]]:
    """As linhas da tabela, os valores do registo aberto e o resto do que o ecra mostra."""
    is_pack = tab == PACKS_TAB
    items = service.list_items(session, access.entity_id)
    names = {item.id: item.name for item in items}
    everything = service.list_products(session, access.entity_id)
    contents = service.pack_contents(session, access.entity_id) if is_pack else {}
    products = [row for row in everything if row.is_pack == is_pack]
    rows = [_product_row(row, names, contents.get(row.id, [])) for row in products]
    product = next((row for row in products if row.number == editing), None)
    current = _product_form(product, contents.get(product.id, [])) if product else None
    used = {item["product"] for item in (current or {}).get("artigos", [])}
    margin = read_settings(session, access.entity_id).target_margin
    extra = {
        "cover": (product.image_path or "") if product else "",
        "code_locked": product is not None and service.barcode_locked(session, product),
        "price_hint": _price_hint(product, contents.get(product.id, []), margin) if product else "",
        "choices": [
            {
                "field": field,
                "label": label,
                # Um valor inativo so aparece no artigo que ja o tem.
                "items": [
                    item for item in items
                    if item.kind == item_kind and (item.is_active or (current or {}).get(field) == str(item.id))
                ],
            }
            for field, label, item_kind in (
                ("categoria", "Categoria", "category"), ("marca", "Marca", "brand"), ("grupo", "Grupo", "group"))
            if not (is_pack and item_kind != "category")
        ],
        "components": [
            row for row in everything if not row.is_pack and (row.is_active or str(row.number) in used)
        ] if is_pack else [],
    }
    return rows, current, extra


def _page(
    request: Request,
    session: Session,
    access: MenuAccess,
    tab: str,
    editing: int | None,
    *,
    typed: dict[str, Any] | None = None,
    error: str = "",
) -> Response:
    kind, plural, singular, feminine = TABS[tab]
    context: dict[str, Any] = {
        **get_app_shell_context_v1(
            session,
            user_id=access.user["id"],
            entity_id=access.entity_id,
            menu_key=MENU_KEY,
            visible_menu_keys=access.visible_menu_keys,
        ),
        "route": ROUTE,
        "tabs": TAB_LINKS,
        "import_route": IMPORT_ROUTE if can_import(session, access) else "",
        "tab": tab,
        "plural": plural,
        "singular": singular,
        "feminine": feminine,
        "products": not kind,
        "packs": tab == PACKS_TAB,
        "can_create": ACTION_CRIAR in access.actions,
        "can_edit": ACTION_EDITAR in access.actions,
        "can_delete": ACTION_ELIMINAR in access.actions,
        "pos_route": MODULE_MENUS["cantina_pos"].route if "cantina_pos" in access.visible_menu_keys else "",
        "cover_max_mb": MAX_MB,
        "error": error,
    }
    current = None
    if kind:
        items = service.list_items(session, access.entity_id, kind)
        rows = [{"key": item.id, "label": item.name, "is_active": item.is_active} for item in items]
        item = next((item for item in items if item.id == editing), None)
        if item:
            current = {"nome": item.name, "estado": ACTIVE if item.is_active else INACTIVE}
    else:
        rows, current, extra = _catalog_context(session, access, tab, editing)
        context |= extra
    if error and editing is not None and current is None:
        return _back(tab, error=error)  # alguem eliminou o registo entretanto: ja nao ha formulario
    if typed and current and context.get("code_locked"):
        typed = {**typed, "codigo_barras": current["codigo_barras"]}  # bloqueado: mostra sempre o que esta gravado
    context |= {
        "active_rows": [row for row in rows if row["is_active"]],
        "inactive_rows": [row for row in rows if not row["is_active"]],
        "editing": editing if current else None,
        "edit_values": (typed or current) if current else {},
        "create_values": typed if typed and editing is None else {},
    }
    return templates.TemplateResponse(
        request,
        "modules/canteen/catalog.html",
        context,
        status_code=422 if error else 200,
        headers={"Cache-Control": "no-store"},
    )


def _back(tab: str, **message: str) -> Response:
    return RedirectResponse(url=f"{ROUTE}?{urlencode({'tab': tab, **message})}", status_code=status.HTTP_303_SEE_OTHER)


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def catalog_page(request: Request, tab: str = PRODUCTS_TAB, editar: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        return _page(request, session, access, tab if tab in TABS else PRODUCTS_TAB, record_key(editar))


# ###################################################################################
# (3) GRAVAR E ELIMINAR
# ###################################################################################
def _save(
    session: Session, entity_id: int, tab: str, key: int | None, typed: dict[str, Any], image: UploadFile | None,
    remove_image: bool,
) -> None:
    """Grava e faz commit. Um ficheiro so fica no disco se a base de dados ficar com ele."""
    is_active = typed["estado"] != INACTIVE
    kind = TABS[tab][0]
    if kind:
        service.save_item(session, entity_id, kind, typed["nome"], is_active, key)
        session.commit()
        return
    product = service.save_product(
        session,
        entity_id,
        ProductInput(
            title=typed["nome"], category_id=typed["categoria"], brand_id=typed["marca"], group_id=typed["grupo"],
            size=typed["peso"],
            barcode=typed["codigo_barras"], price=typed["preco"], min_stock=typed["stock_minimo"], is_active=is_active,
            is_final=typed["produto_final"] != "nao",
            items=tuple(PackItemInput(record_key(row["product"]), row["quantity"]) for row in typed["artigos"]),
        ),
        key,
        is_pack=tab == PACKS_TAB,
    )
    old_image, new_image = product.image_path, ""
    if image is not None and image.filename:
        new_image = store_cover(image.file, "A imagem")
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


def _delete(session: Session, entity_id: int, tab: str, key: int | None) -> None:
    if key is None:
        raise CatalogError("Este registo já não existe.")
    if TABS[tab][0]:
        service.delete_item(session, entity_id, TABS[tab][0], key)
        session.commit()
    else:
        image = service.delete_product(session, entity_id, key, tab == PACKS_TAB)
        session.commit()
        delete_cover(image)


@router.post(ROUTE, response_class=HTMLResponse, name=f"{MENU_KEY}_gravar")
def catalog_save(
    request: Request,
    tab: str = PRODUCTS_TAB,
    editar: str = "",
    operacao: str = Form("guardar"),
    nome: str = Form(""),
    categoria: str = Form(""),
    marca: str = Form(""),
    grupo: str = Form(""),
    peso: str = Form(""),
    codigo_barras: str = Form(""),
    preco: str = Form(""),
    stock_minimo: str = Form(""),
    produto_final: str = Form("sim"),
    estado: str = Form(ACTIVE),
    artigo: list[str] = Form([]),
    quantidade: list[str] = Form([]),
    capa: UploadFile | None = File(None),
    retirar_capa: str = Form(""),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        key = record_key(editar)
        deleting = operacao == "eliminar"
        needed = ACTION_ELIMINAR if deleting else ACTION_EDITAR if editar else ACTION_CRIAR
        if needed not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        if tab not in TABS or (editar and key is None):
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        if len(artigo) != len(quantidade):
            return refuse(request, "O formulário chegou incompleto. Volte a abrir o ecrã.", status.HTTP_400_BAD_REQUEST)
        singular, feminine = TABS[tab][2].capitalize(), TABS[tab][3]
        if deleting:
            try:
                _delete(session, access.entity_id, tab, key)
            except CatalogError as error:
                session.rollback()
                return _back(tab, error=str(error))
            return _back(tab, success=f"{singular} eliminad{'a' if feminine else 'o'}.")
        typed = {
            "nome": nome, "categoria": categoria, "marca": marca, "peso": peso, "codigo_barras": codigo_barras,
            "preco": preco, "stock_minimo": stock_minimo, "estado": estado,
            "produto_final": produto_final, "grupo": grupo,
            # Uma linha sem artigo e uma linha que a pessoa nao chegou a usar.
            "artigos": [{"product": row[0], "quantity": row[1]} for row in zip(artigo, quantidade) if row[0].strip()],
        }
        try:
            _save(session, access.entity_id, tab, key, typed, capa, bool(retirar_capa))
        except CatalogError as error:
            session.rollback()
            return _page(request, session, access, tab, key, typed=typed, error=str(error))
        return _back(tab, success=f"{singular} guardad{'a' if feminine else 'o'}.")


__all__ = ["IMPORT_ROUTE", "MENU_KEY", "ROUTE", "TAB_LINKS", "can_import", "router"]
