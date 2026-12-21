"""Rotas nativas do Adam. A sessão e a entidade são sempre resolvidas no servidor."""
import logging
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from appgenesis.db.session import SessionLocal
from appgenesis.services.request_cache import bypass_request_cache, clear_request_cache, request_cache
from appgenesis.models import EntityMember, EntityUser, MemberEntity, User
from appgenesis.services.i18n import load_translations, resolve_request_language
from appgenesis.domains.adam.context import load_context
from appgenesis.domains.adam import service
from appgenesis.admin_subprocesses.repositories.functions_repository import active_role_values
from appgenesis.domains.adam.diagnostics import departments, diagnosis_member_ids
from appgenesis.services.department_memberships import list_member_departments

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
    # Leituras feitas antes do bloqueio podem estar desatualizadas: esvazia-se e relê-se sem memoria.
    clear_request_cache()
    with bypass_request_cache():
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
    with request_cache(), SessionLocal() as session:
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
    with request_cache(), SessionLocal() as session:
        response = service.status(session, load_context(request, session))
        response["strings"] = load_translations(resolve_request_language(request, session)).get("adam", {})
        return _response(response)


@router.get("/departments")
def adam_departments(request: Request, include_inactive: bool = False, only_inactive: bool = False):
    with request_cache(), SessionLocal() as session:
        ctx = load_context(request, session)
        current = service.status(session, ctx)
        if not current["available"] or not any(
            "department" in capability.get("fields", []) for capability in current["capabilities"]
        ):
            raise HTTPException(403, "Lista de departamentos indisponível.")
        rows = departments(session, ctx)
        names = sorted({str(row["label"]).strip() for row in rows
                        if (include_inactive or row.get("status") == "ativo" or only_inactive)
                        and (not only_inactive or row.get("status") != "ativo")
                        and str(row.get("label") or "").strip()}, key=str.casefold)
        return _response({"departments": [{"id": name, "label": name} for name in names]})


@router.get("/roles")
def adam_roles(request: Request):
    with request_cache(), SessionLocal() as session:
        ctx = load_context(request, session)
        current = service.status(session, ctx)
        if not current["available"] or not any(
            capability.get("key") in {"user.assign_department", "user.remove_department"} for capability in current["capabilities"]
        ):
            raise HTTPException(403, "Lista de cargos indisponível.")
        labels = sorted({label for _, label in active_role_values(session, ctx.entity_id).values()
                         if str(label or "").strip()}, key=str.casefold)
        return _response({"roles": [{"id": label, "label": label} for label in labels]})


@router.get("/collaborators")
def adam_collaborators(request: Request, department: str | None = None, scope: str | None = None):
    with request_cache(), SessionLocal() as session:
        ctx = load_context(request, session)
        current = service.status(session, ctx)
        if not current["available"] or not any(
            "user" in capability.get("fields", []) for capability in current["capabilities"]
        ):
            raise HTTPException(403, "Lista de colaboradores indisponível.")
        rows = session.execute(
            select(EntityUser.id, EntityMember.full_name, EntityMember.id)
            .select_from(EntityUser)
            .join(EntityMember, (EntityMember.entity_id == EntityUser.entity_id) &
                  (EntityMember.id == EntityUser.member_id))
            .join(User, User.member_id == EntityMember.legacy_member_id)
            .join(MemberEntity, (MemberEntity.member_id == User.member_id) &
                  (MemberEntity.entity_id == EntityUser.entity_id))
            .where(EntityUser.entity_id == ctx.entity_id,
                   EntityMember.deleted_at.is_(None),
                   EntityMember.is_collaborator.is_(True),
                   MemberEntity.status == "active",
                   User.system_type == "default")
            .order_by(EntityMember.full_name, EntityUser.id)
        ).all()
        wanted = str(department or "").strip().casefold()
        # Âmbito sempre aplicado: admin = todos (None); líder = só as equipas que lidera. Sem parâmetro que o contorne.
        allowed = diagnosis_member_ids(session, ctx)
        collaborators = [
            {"id": str(local_id), "label": f"{name.strip()} (#{local_id})"}
            for local_id, name, member_id in rows
            if str(name or "").strip()
            and (allowed is None or member_id in allowed)
            and (not wanted or any(
                str(dept or "").strip().casefold() == wanted
                for dept, _ in list_member_departments(
                    session, entity_id=ctx.entity_id, entity_member_id=member_id)
            ))
        ]
        return _response({"collaborators": collaborators})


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
