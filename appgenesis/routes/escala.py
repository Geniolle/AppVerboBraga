"""Rota da Escala (fase 1): datas de culto de um mês para um departamento (docs/specs/escala-v1.md).

A sessão, a entidade e as permissões são sempre resolvidas no servidor, com o mesmo contexto do Adam.
"""

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from appgenesis.db.session import SessionLocal
from appgenesis.domains.adam.context import load_context
from appgenesis.services.access_filter import can_act_on_menu_v1
from appgenesis.services.escala_view import (
    ESCALA_ACTION,
    ESCALA_MENU_KEY,
    EscalaAcessoNegado,
    consultar_datas_da_escala,
    departamentos_permitidos,
)


def allows_escala(session, ctx) -> bool:
    return can_act_on_menu_v1(
        session, user_id=ctx.user_id, entity_id=ctx.entity_id, menu_key=ESCALA_MENU_KEY, action=ESCALA_ACTION
    )

router = APIRouter(prefix="/api/escala", tags=["escala"])


@router.get("/opcoes")
def opcoes_da_escala(request: Request):
    # Departamentos que o utilizador pode escolher no painel (mesma regra da consulta).
    with SessionLocal() as session:
        ctx = load_context(request, session)
        if not allows_escala(session, ctx):
            raise HTTPException(403, "Sem acesso ao menu Escala.")
        permitidos = departamentos_permitidos(session, entity_id=ctx.entity_id, user_id=ctx.user_id)
    departamentos = sorted(
        ({"id": dept_id, "nome": nome} for dept_id, nome in permitidos.items()),
        key=lambda item: item["nome"].lower(),
    )
    return JSONResponse({"departamentos": departamentos}, headers={"Cache-Control": "no-store"})


@router.get("/datas")
def datas_da_escala(
    request: Request,
    department_id: int = Query(..., ge=1),
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
):
    with SessionLocal() as session:
        ctx = load_context(request, session)
        try:
            payload = consultar_datas_da_escala(
                session,
                entity_id=ctx.entity_id,
                user_id=ctx.user_id,
                department_id=department_id,
                year=year,
                month=month,
            )
        except EscalaAcessoNegado as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})
