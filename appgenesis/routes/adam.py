"""Rotas nativas do Adam. A sessão e a entidade são sempre resolvidas no servidor.

As respostas montam-se aqui para o site e para o app (`mobile_adam.py`); só muda quem lê a sessão (`load`).
"""
import logging
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from appgenesis.db.session import SessionLocal
from appgenesis.services.request_cache import clear_request_cache, request_cache
from appgenesis.services.i18n import load_translations, resolve_request_language
from appgenesis.domains.adam.context import load_context
from appgenesis.domains.adam import forms, service
from appgenesis.domains.adam.presentation import with_lines
from appgenesis.domains.adam.record_fill import MAX_ANSWER

router = APIRouter(prefix="/api/adam", tags=["adam"])
logger = logging.getLogger(__name__)


MAX_MESSAGE = 500


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field("", max_length=MAX_ANSWER)
    capability: str | None = Field(None, max_length=80)
    params: dict[str, str] = Field(default_factory=dict, max_length=8)
    suggested: bool = False
    # Preenchimento em curso a que `message` responde. Só assim o texto pode ser longo.
    draft: str | None = Field(None, max_length=40)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: str = Field(min_length=10, max_length=100)
    cancel: bool = False


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    execution: bool = False
    preventive: bool = False
    voice: bool = False
    fill_records: bool = False


def _transaction_context(request, session, load=None):
    load = load or load_context
    ctx = load(request, session)
    service._lock(session, ctx)
    # Leituras feitas antes do bloqueio podem estar desatualizadas: esvazia-se e relê-se da base de dados.
    # A memória fica ligada: sem ela, as permissões de um não administrador custam mais de mil consultas.
    clear_request_cache()
    fresh = load(request, session)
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
    return _response(with_lines({"state": state, "message": message, "evidence":[{"reference": reference}]}))


def _mutation(request, operation, load=None):
    with request_cache(), SessionLocal() as session:
        try:
            response = operation(session, _transaction_context(request, session, load))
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
        return _response(with_lines(response))


@router.get("/status")
def adam_status(request: Request):
    with request_cache(), SessionLocal() as session:
        response = service.status(session, load_context(request, session))
        response["strings"] = load_translations(resolve_request_language(request, session)).get("adam", {})
        return _response(response)


def form_response(request, capability, fields, department, load=None):
    with request_cache(), SessionLocal() as session:
        ctx = (load or load_context)(request, session)
        current = service.status(session, ctx)
        only = [name for name in fields.split(",") if name]
        return _response(forms.build(session, ctx, current, capability, only, department))


def ask_response(request, data: Ask, load=None):
    if any(len(k) > 80 or len(v) > 300 for k, v in data.params.items()):
        raise HTTPException(422, "Parâmetros demasiado extensos.")
    if not data.draft and len(data.message) > MAX_MESSAGE:
        raise HTTPException(422, "Pergunta demasiado longa.")
    return _mutation(request, lambda session, ctx: service.converse(
        session, ctx, data.message, data.capability, data.params, data.suggested, data.draft), load)


def confirm_response(request, data: Confirm, load=None):
    return _mutation(request, lambda session, ctx: service.confirm(session, ctx, data.confirmation, data.cancel), load)


@router.get("/form")
def adam_form(request: Request, capability: str = Query(max_length=80), fields: str = Query("", max_length=400),
              department: str = Query("", max_length=300)):
    return form_response(request, capability, fields, department)


@router.post("/ask")
def adam_ask(request: Request, data: Ask):
    return ask_response(request, data)


@router.post("/confirm")
def adam_confirm(request: Request, data: Confirm):
    return confirm_response(request, data)


@router.post("/settings")
def adam_settings(request: Request, data: Settings):
    return _mutation(request, lambda session, ctx: service.configure(session, ctx, data.model_dump()))


@router.post("/preventive")
def adam_preventive(request: Request):
    return _mutation(request, service.preventive)
