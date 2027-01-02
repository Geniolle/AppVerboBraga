"""Scanner de Mercadorias no app: le as fotografias e regista a entrada ou a saida que a pessoa confirmou.

O acesso e o do menu mercadorias_movimentos no site. So `/registar` grava, pelas mesmas funcoes do site.
Erros no formato do app (`MobileRoute`). Regras: docs/specs/mercadorias-v1.md.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from appgenesis.modules.bookstore.catalog import CatalogError, sort_key
from appgenesis.modules.bookstore.covers import MAX_MB
from appgenesis.modules.supplies import catalog, scan, stock
from appgenesis.routes.bookstore.access import MenuAccess, access_for, menu_actions
from appgenesis.routes.mobile_routes import MOBILE_API_PREFIX, MobileRoute, _authenticated
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EXIBIR

router = APIRouter(prefix=f"{MOBILE_API_PREFIX}/supplies/scanner", tags=["mobile"], route_class=MobileRoute)

MENU_KEY = "mercadorias_movimentos"
PRODUCTS_MENU_KEY = "mercadorias_produtos"
NO_VIEW = "Não tem permissão para ver as mercadorias."
NO_CREATE = "Não tem permissão para registar entradas e saídas."
NO_NEW_PRODUCT = "Não tem permissão para criar produtos. Escolha um que já exista."


# ###################################################################################
# (1) ACESSO
# ###################################################################################
def _access(session: Session, actor: Any, action: str, message: str) -> MenuAccess:
    user = {"id": actor.user_id, "full_name": actor.full_name, "login_email": actor.login_email,
            "entity_user_id": actor.entity_user_id}
    access = access_for(session, user, actor.entity_id, MENU_KEY)
    if action not in access.actions:
        raise HTTPException(403, detail={"code": "PEDIDO_RECUSADO", "message": message})
    return access


def _creates_products(session: Session, access: MenuAccess) -> bool:
    return ACTION_CRIAR in menu_actions(session, access, PRODUCTS_MENU_KEY)


# ###################################################################################
# (2) ABRIR O ECRA
# ###################################################################################
@router.get("")
def supplies_start(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        access = _access(session, actor, ACTION_EXIBIR, NO_VIEW)
        entity_id = access.entity_id

        def choices(kind: str) -> list[dict[str, Any]]:
            return [{"id": row.id, "name": row.name}
                    for row in catalog.list_items(session, entity_id, kind) if row.is_active]

        return {
            "products": [
                {"number": row.number, "name": row.name, "stock": row.stock_quantity}
                for row in catalog.list_products(session, entity_id) if row.is_active
            ],
            # None: a pessoa so consulta o stock.
            "register": {
                "scanner": scan.is_enabled(),
                "max_photos": scan.MAX_PHOTOS,
                "can_create_products": _creates_products(session, access),
                "categories": choices("category"),
                "reasons": choices("exit_reason"),
                "departments": [
                    {"id": row.id, "name": row.name} for row in stock.list_departments(session, entity_id)],
                "defaults": asdict(catalog.scan_defaults(session, entity_id)),
            } if ACTION_CRIAR in access.actions else None,
        }


# ###################################################################################
# (3) LER AS FOTOGRAFIAS
# ###################################################################################
@router.post("/ler")
def supplies_read(request: Request, fotos: list[UploadFile] = File(...)) -> dict[str, Any]:
    # A ligacao a base de dados fecha antes do pedido ao servico, que pode demorar.
    with _authenticated(request) as (session, actor):
        access = _access(session, actor, ACTION_CRIAR, NO_CREATE)
        known = [
            scan.KnownProduct(row.number, row.name)
            for row in catalog.list_products(session, access.entity_id) if row.is_active
        ]
    try:
        lines = scan.scan(
            [photo.file.read(MAX_MB * 1024 * 1024 + 1) for photo in fotos[:scan.MAX_PHOTOS + 1]], known)
    except (scan.ScanError, CatalogError) as error:
        raise HTTPException(422, detail={"code": "LEITURA_RECUSADA", "message": str(error)}) from error
    return {"lines": [
        {
            "product": line.product.number if line.product else None, "name": line.name, "quantity": line.quantity,
            "sure": line.sure, "similar": asdict(line.similar) if line.similar else None,
        }
        for line in lines
    ]}


# ###################################################################################
# (4) REGISTAR O QUE A PESSOA CONFIRMOU
# ###################################################################################
class LineBody(BaseModel):
    product: int | None = None
    # So num produto novo.
    name: str = Field("", max_length=200)
    category: int | None = None
    quantity: int = Field(ge=1, le=99999)
    expires_on: str = Field("", max_length=10)


class RegisterBody(BaseModel):
    request_key: str = Field(max_length=32)
    direction: Literal["entry", "exit"]
    origin: str = Field("", max_length=20)
    supplier: str = Field("", max_length=200)
    total: str = Field("", max_length=20)
    reason: int | None = None
    department: int | None = None
    notes: str = Field("", max_length=stock.MAX_NOTES)
    lines: list[LineBody] = Field(max_length=stock.MAX_LINES)


def _line_inputs(session: Session, access: MenuAccess, body: RegisterBody) -> list[stock.LineInput]:
    """As linhas para gravar. Um produto novo nasce aqui, na mesma transacao da entrada."""
    created: dict[str, int] = {}
    inputs = []
    for line in body.lines:
        number = line.product
        if number is None:
            if body.direction == "exit":
                raise CatalogError(f"{line.name.strip() or 'Um produto'} não existe nos produtos. Não pode sair.")
            if not _creates_products(session, access):
                raise CatalogError(NO_NEW_PRODUCT)
            key = sort_key(line.name)
            if key not in created:
                created[key] = catalog.save_product(
                    session, access.entity_id, catalog.ProductInput(line.name, str(line.category or ""))).number
            number = created[key]
        inputs.append(stock.LineInput(number, str(line.quantity), line.expires_on))
    return inputs


@router.post("/registar")
def supplies_register(request: Request, body: RegisterBody) -> dict[str, str]:
    with _authenticated(request) as (session, actor):
        access = _access(session, actor, ACTION_CRIAR, NO_CREATE)
        entity_id, author = access.entity_id, stock.Actor(access.user["id"], access.user["full_name"])
        today = stock.today().isoformat()
        try:
            # Antes de criar produtos: o mesmo pedido repetido ja os criou da primeira vez.
            done = stock.find_request(session, entity_id, body.request_key)
            if done is None:
                lines = _line_inputs(session, access, body)
                if body.direction == "entry":
                    done = stock.register_entry(
                        session, entity_id, body.request_key,
                        stock.EntryInput(body.origin, today, body.supplier, body.total, body.notes), lines, author)
                else:
                    done = stock.register_exit(
                        session, entity_id, body.request_key,
                        stock.ExitInput(str(body.reason or ""), str(body.department or ""), today, body.notes),
                        lines, author)
                session.commit()
        except CatalogError as error:
            session.rollback()
            raise HTTPException(409, detail={"code": "MOVIMENTO_RECUSADO", "message": str(error)}) from error
        return {"message": f"{'Entrada' if done.kind == 'entry' else 'Saída'} {done.number} registada."}


__all__ = ["router"]
