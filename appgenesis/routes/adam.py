"""Rotas nativas do Adam. A sessão e a entidade são sempre resolvidas no servidor."""
import logging
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from appgenesis.db.session import SessionLocal
from appgenesis.services.i18n import load_translations, resolve_request_language
from appgenesis.domains.adam.context import load_context
from appgenesis.domains.adam import service

router = APIRouter(prefix="/api/adam", tags=["adam"])
logger = logging.getLogger(__name__)


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field("", max_length=500)
    capability: str | None = Field(None, max_length=80)
    params: dict[str, str] = Field(default_factory=dict, max_length=8)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: str = Field(min_length=10, max_length=100)
    cancel: bool = False


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    execution: bool = False
    preventive: bool = False


def _transaction_context(request, session):
    ctx = load_context(request, session)
    service._lock(session, ctx)
    fresh = load_context(request, session)
    if (fresh.entity_id, fresh.user_id) != (ctx.entity_id, ctx.user_id):
        raise HTTPException(403, "Sessão ou entidade alterada.")
    return fresh


def _response(value):
    return JSONResponse(value, headers={"Cache-Control": "no-store"})


def _problem(exc, state):
    reference = uuid4().hex
    logger.error("Adam %s reference=%s type=%s", state, reference, type(exc).__name__)
    message = ("O resultado da gravação não pôde ser confirmado. Verifique a configuração antes de repetir."
               if state == "RESULTADO_DESCONHECIDO" else
               "Não foi possível concluir a operação. O problema deve ser analisado pelo suporte.")
    return _response({"state": state, "message": message, "evidence":[{"reference": reference}]})


def _mutation(request, operation):
    with SessionLocal() as session:
        try:
            response = operation(session, _transaction_context(request, session))
        except HTTPException:
            session.rollback()
            raise
        except Exception as exc:
            session.rollback()
            return _problem(exc, "ERRO_TECNICO")
        try:
            session.commit()
        except Exception as exc:
            session.rollback()
            return _problem(exc, "RESULTADO_DESCONHECIDO")
        return _response(response)


@router.get("/status")
def adam_status(request: Request):
    with SessionLocal() as session:
        response = service.status(session, load_context(request, session))
        response["strings"] = load_translations(resolve_request_language(request)).get("adam", {})
        return _response(response)


@router.post("/ask")
def adam_ask(request: Request, data: Ask):
    if any(len(k) > 80 or len(v) > 300 for k, v in data.params.items()):
        return JSONResponse({"detail": "Parâmetros demasiado extensos."}, status_code=422)
    return _mutation(request, lambda session, ctx: service.converse(
        session, ctx, data.message, data.capability, data.params))


@router.post("/confirm")
def adam_confirm(request: Request, data: Confirm):
    return _mutation(request, lambda session, ctx: service.confirm(session, ctx, data.confirmation, data.cancel))


@router.post("/settings")
def adam_settings(request: Request, data: Settings):
    return _mutation(request, lambda session, ctx: service.configure(session, ctx, data.model_dump()))


@router.post("/preventive")
def adam_preventive(request: Request):
    return _mutation(request, service.preventive)
