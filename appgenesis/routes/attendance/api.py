"""API JSON do agente de presencas (autenticada por token Bearer de dispositivo)."""

from __future__ import annotations

import json
import logging
import math
from datetime import date as date_cls
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models.attendance import AttendanceDevice, AttendanceSettings, FaceConsent, FaceEmbedding
from appgenesis.models.member import MemberEntity
from appgenesis.services.attendance_crypto import AttendanceDataError, AttendanceKeyMissingError, decode_vector
from appgenesis.services.attendance_devices import authenticate_device, record_presences
from appgenesis.services.attendance_face_engine import MODEL_VERSION
from appgenesis.services.attendance_open_faces import OpenFaceExpiredError, store_open_face
from appgenesis.services.attendance_schedule import LISBON, ensure_occurrences_for_date, list_occurrences_for_agent

router = APIRouter(prefix="/api/attendance/v1")

MAX_RECORD_ITEMS = 500
MAX_BODY_BYTES = 1024 * 1024
MAX_OPEN_FACE_BODY_BYTES = 512 * 1024
MAX_CROP_BYTES = 200 * 1024
VECTOR_SIZE = 128
KEY_MISSING_DETAIL = "ATTENDANCE_DATA_KEY em falta ou inválida no servidor."
log = logging.getLogger(__name__)


def _lisbon_today() -> date_cls:
    return datetime.now(LISBON).date()


def _key_missing() -> HTTPException:
    # 503: o agente trata 5xx como transitorio e guarda os dados na fila ate a chave ser configurada.
    log.error("ATTENDANCE_DATA_KEY em falta ou invalida: API do agente indisponivel.")
    return HTTPException(status_code=503, detail=KEY_MISSING_DETAIL)


def _module_enabled(session: Session, entity_id: int) -> bool:
    cfg = session.get(AttendanceSettings, entity_id)
    return bool(cfg and cfg.enabled)


def require_device(request: Request, session: Session) -> AttendanceDevice:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip()
    device = authenticate_device(session, token) if scheme.lower() == "bearer" and token else None
    if device is None:
        raise HTTPException(status_code=401, detail="Token inválido.", headers={"WWW-Authenticate": "Bearer"})
    return device


@router.get("/occurrences")
def get_occurrences(request: Request, date: str) -> JSONResponse:
    with SessionLocal() as session:
        device = require_device(request, session)
        try:
            day = date_cls.fromisoformat(date)
        except ValueError:
            raise HTTPException(status_code=422, detail="Data inválida.")
        # Relogio do agente errado criaria ocorrencias passadas/futuras: so hoje (Lisboa) +-1 dia.
        if abs((day - _lisbon_today()).days) > 1:
            raise HTTPException(status_code=422, detail="Data fora do intervalo: verifique o relógio do agente.")
        if not _module_enabled(session, device.entity_id):
            return JSONResponse({"items": []})
        ensure_occurrences_for_date(session, entity_id=device.entity_id, day=day)
        return JSONResponse({"items": list_occurrences_for_agent(session, entity_id=device.entity_id, day=day)})


@router.get("/embeddings")
def get_embeddings(request: Request) -> JSONResponse:
    with SessionLocal() as session:
        device = require_device(request, session)
        if not _module_enabled(session, device.entity_id):
            return JSONResponse({"model_version": MODEL_VERSION, "items": []})
        rows = session.scalars(
            select(FaceEmbedding)
            .where(
                FaceEmbedding.entity_id == device.entity_id,
                FaceEmbedding.member_id.in_(
                    select(FaceConsent.member_id).where(
                        FaceConsent.entity_id == device.entity_id, FaceConsent.revoked_at.is_(None)
                    )
                ),
                FaceEmbedding.member_id.in_(
                    select(MemberEntity.member_id).where(
                        MemberEntity.entity_id == device.entity_id, MemberEntity.status == "active"
                    )
                ),
            )
            .order_by(FaceEmbedding.id)
        ).all()
        items = []
        for r in rows:
            try:
                items.append({"member_id": int(r.member_id), "vector": decode_vector(r.vector_encrypted)})
            except AttendanceKeyMissingError:
                raise _key_missing()
            except AttendanceDataError:
                log.warning("Embedding %s ilegivel; ignorado.", r.id)
    return JSONResponse({"model_version": MODEL_VERSION, "items": items})


def _auth_entity(request: Request) -> tuple[int, bool]:
    """(entity_id do dispositivo, modulo ligado?)."""
    with SessionLocal() as session:
        entity_id = int(require_device(request, session).entity_id)
        return entity_id, _module_enabled(session, entity_id)


def _record(entity_id: int, items: list) -> dict:
    with SessionLocal() as session:
        return record_presences(session, entity_id=entity_id, items=items)


@router.post("/records")
async def post_records(request: Request) -> JSONResponse:
    entity_id, enabled = await run_in_threadpool(_auth_entity, request)  # auth antes de ler o corpo
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Corpo demasiado grande.")
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Corpo demasiado grande.")
    try:
        body = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=422, detail="JSON inválido.")
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise HTTPException(status_code=422, detail="Campo items em falta.")
    if len(items) > MAX_RECORD_ITEMS:
        raise HTTPException(status_code=413, detail="Demasiados itens.")
    if not enabled:  # modulo desligado: 2xx para o agente esvaziar a fila, nada gravado
        return JSONResponse({"accepted": 0, "ignored": len(items)})
    return JSONResponse(await run_in_threadpool(_record, entity_id, items))


def _store_open(entity_id: int, **kwargs) -> int:
    with SessionLocal() as session:
        try:
            return int(store_open_face(session, entity_id=entity_id, **kwargs).id)
        except LookupError:
            raise HTTPException(status_code=404, detail="Ocorrência não encontrada.")
        except OpenFaceExpiredError:
            raise HTTPException(status_code=410, detail="Ocorrência expirada.")
        except AttendanceKeyMissingError:
            raise _key_missing()


def _parse_dt(value: object) -> datetime:
    try:
        at = datetime.fromisoformat(str(value))
    except ValueError:
        raise HTTPException(status_code=422, detail="Data inválida.")
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _parse_vector(value: object) -> list[float]:
    try:
        vec = json.loads(str(value))
    except ValueError:
        raise HTTPException(status_code=422, detail="Vetor inválido.")
    if (
        not isinstance(vec, list)
        or len(vec) != VECTOR_SIZE
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vec)
    ):
        raise HTTPException(status_code=422, detail="Vetor inválido.")
    return [float(v) for v in vec]


@router.post("/open-faces", status_code=201)
async def post_open_face(request: Request) -> JSONResponse:
    entity_id, enabled = await run_in_threadpool(_auth_entity, request)  # auth antes de ler o corpo
    if not enabled:  # modulo desligado: 202 sem gravar, o agente confirma e larga o item
        return JSONResponse({"id": None}, status_code=202)
    declared = request.headers.get("content-length", "")
    if not declared.isdigit():
        raise HTTPException(status_code=411, detail="Content-Length obrigatório.")
    if int(declared) > MAX_OPEN_FACE_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Corpo demasiado grande.")
    try:
        form = await request.form()
    except Exception:
        raise HTTPException(status_code=422, detail="Formulário inválido.")
    crop = form.get("crop")
    if not hasattr(crop, "read"):
        raise HTTPException(status_code=422, detail="Recorte em falta.")
    data = await crop.read(MAX_CROP_BYTES + 1)
    if len(data) > MAX_CROP_BYTES:
        raise HTTPException(status_code=413, detail="Recorte demasiado grande.")
    try:
        occurrence_id = int(str(form.get("occurrence_id")))
        capture_count = int(str(form.get("capture_count")))
    except ValueError:
        raise HTTPException(status_code=422, detail="Campos inválidos.")
    if capture_count < 1:
        raise HTTPException(status_code=422, detail="capture_count inválido.")
    face_id = await run_in_threadpool(
        _store_open,
        entity_id,
        occurrence_id=occurrence_id,
        crop=data,
        vector=_parse_vector(form.get("vector")),
        capture_count=capture_count,
        first_seen_at=_parse_dt(form.get("first_seen_at")),
        last_seen_at=_parse_dt(form.get("last_seen_at")),
    )
    return JSONResponse({"id": face_id}, status_code=201)
