"""API JSON do agente de presencas (autenticada por token Bearer de dispositivo)."""

from __future__ import annotations

from datetime import date as date_cls

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models.attendance import AttendanceDevice, FaceConsent, FaceEmbedding
from appgenesis.services.attendance_crypto import decode_vector
from appgenesis.services.attendance_devices import authenticate_device, record_presences
from appgenesis.services.attendance_face_engine import MODEL_VERSION
from appgenesis.services.attendance_schedule import ensure_occurrences_for_date, list_occurrences_for_agent

router = APIRouter(prefix="/api/attendance/v1")

MAX_RECORD_ITEMS = 500


def require_device(request: Request, session: Session) -> AttendanceDevice:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip()
    device = authenticate_device(session, token) if scheme.lower() == "bearer" and token else None
    if device is None:
        raise HTTPException(status_code=401, detail="Token inválido.", headers={"WWW-Authenticate": "Bearer"})
    return device


@router.get("/occurrences")
def get_occurrences(request: Request, date: str) -> JSONResponse:
    try:
        day = date_cls.fromisoformat(date)
    except ValueError:
        raise HTTPException(status_code=422, detail="Data inválida.")
    with SessionLocal() as session:
        device = require_device(request, session)
        ensure_occurrences_for_date(session, entity_id=device.entity_id, day=day)
        return JSONResponse({"items": list_occurrences_for_agent(session, entity_id=device.entity_id, day=day)})


@router.get("/embeddings")
def get_embeddings(request: Request) -> JSONResponse:
    with SessionLocal() as session:
        device = require_device(request, session)
        rows = session.scalars(
            select(FaceEmbedding)
            .where(
                FaceEmbedding.entity_id == device.entity_id,
                FaceEmbedding.member_id.in_(
                    select(FaceConsent.member_id).where(
                        FaceConsent.entity_id == device.entity_id, FaceConsent.revoked_at.is_(None)
                    )
                ),
            )
            .order_by(FaceEmbedding.id)
        ).all()
        items = [{"member_id": int(r.member_id), "vector": decode_vector(r.vector_encrypted)} for r in rows]
    return JSONResponse({"model_version": MODEL_VERSION, "items": items})


@router.post("/records")
async def post_records(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="JSON inválido.")
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise HTTPException(status_code=422, detail="Campo items em falta.")
    with SessionLocal() as session:
        device = require_device(request, session)
        if len(items) > MAX_RECORD_ITEMS:
            raise HTTPException(status_code=413, detail="Demasiados itens.")
        return JSONResponse(record_presences(session, entity_id=device.entity_id, items=items))
