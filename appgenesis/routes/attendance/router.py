"""Presencas: formularios de administracao (so admin da entidade; suporte em modo leitura nao altera)."""

from __future__ import annotations

import json
from datetime import date, time
from typing import AsyncGenerator
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette import status
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from appgenesis.db.session import SessionLocal
from appgenesis.models.attendance import AttendanceService, AttendanceSettings
from appgenesis.models.member import MemberEntity
from appgenesis.services.attendance_consent import (
    ConsentTermMissingError,
    MemberNotInEntityError,
    add_member_embedding,
    erase_member_attendance_data,
    get_face_engine,
    grant_consent,
    revoke_consent,
    update_consent_term,
)
from appgenesis.services.attendance_crypto import AttendanceKeyMissingError
from appgenesis.services.attendance_devices import create_device, revoke_device
from appgenesis.services.attendance_face_engine import (
    MAX_IMAGE_BYTES,
    FaceEngineError,
    InvalidImageError,
    MultipleFacesError,
    NoFaceError,
)
from appgenesis.services.attendance_page import DEVICE_TOKEN_SESSION_KEY
from appgenesis.services.attendance_schedule import save_service
from appgenesis.services.permissions import get_user_entity_permissions, is_entity_admin_v1
from appgenesis.services.session import get_current_user, get_session_entity_id

router = APIRouter()

# ###################################################################################
# (1) REDIRECTS E CONTROLO DE ACESSO
# ###################################################################################

CULTOS = "presencas-cultos-card"
DISPOSITIVOS = "presencas-dispositivos-card"
CONFIGURACAO = "presencas-configuracao-card"
CONSENTIMENTOS = "presencas-consentimentos-card"

MAX_PHOTO_BYTES = MAX_IMAGE_BYTES
MAX_UPLOAD_BODY = MAX_PHOTO_BYTES + 64 * 1024
MAX_ABSENCE_STREAK = 52
MEMBER_NOT_FOUND = "Membro não encontrado nesta entidade."
PHOTO_TOO_LARGE = "A foto excede 10 MB."


def _redirect(target: str, success: str = "", error: str = "") -> RedirectResponse:
    query = {"menu": "presencas", "target": target}
    if success:
        query["attendance_success"] = success
    if error:
        query["attendance_error"] = error
    return RedirectResponse(url="/users/new?" + urlencode(query) + "#" + target, status_code=status.HTTP_303_SEE_OTHER)


def _login_redirect() -> RedirectResponse:
    return RedirectResponse(url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND)


def _access(request: Request, session: Session, target: str) -> tuple[dict, int] | RedirectResponse:
    user = get_current_user(request, session)
    if user is None:
        return _login_redirect()
    entity_id = get_session_entity_id(request)
    if entity_id is None or not is_entity_admin_v1(session, user["id"], user["login_email"], entity_id):
        return _redirect(target, error="Somente o administrador da entidade pode gerir as presenças.")
    permissions = get_user_entity_permissions(session, user["id"], user["login_email"], entity_id)
    if permissions.get("support_read_only"):
        return _redirect(target, error="Acesso de suporte em modo de leitura: não é possível alterar dados.")
    return user, entity_id


def _member_link(session: Session, entity_id: int, member_id: str) -> MemberEntity | None:
    if not str(member_id).isdigit():
        return None
    return session.scalar(
        select(MemberEntity).where(MemberEntity.entity_id == entity_id, MemberEntity.member_id == int(member_id))
    )


# ###################################################################################
# (2) CULTOS
# ###################################################################################


def _parse_service_form(fields: dict[str, str]) -> dict:
    weekday = fields["weekday"].strip()
    service_date = fields["service_date"].strip()
    if weekday and not weekday.isdigit():
        raise ValueError("Dia da semana inválido.")
    try:
        data = {
            "name": fields["name"],
            "weekday": int(weekday) if weekday else None,
            "service_date": date.fromisoformat(service_date) if service_date else None,
        }
    except ValueError:
        raise ValueError("Data inválida.") from None
    for key in ("start_time", "end_time", "capture_start", "capture_end"):
        raw = fields[key].strip()
        try:
            data[key] = time.fromisoformat(raw) if raw else None
        except ValueError:
            raise ValueError("Indique as horas de início, fim e captura.") from None
    return data


@router.post("/users/attendance/services")
def save_service_handler(
    request: Request,
    service_id: str = Form(""),
    name: str = Form(""),
    weekday: str = Form(""),
    service_date: str = Form(""),
    start_time: str = Form(""),
    end_time: str = Form(""),
    capture_start: str = Form(""),
    capture_end: str = Form(""),
) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CULTOS)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        try:
            data = _parse_service_form(
                {"name": name, "weekday": weekday, "service_date": service_date, "start_time": start_time,
                 "end_time": end_time, "capture_start": capture_start, "capture_end": capture_end}
            )
            if service_id.strip():
                if not service_id.strip().isdigit():
                    raise LookupError("Culto não encontrado.")
                data["id"] = int(service_id)
            save_service(session, entity_id=entity_id, data=data)
        except (ValueError, LookupError) as error:
            session.rollback()
            return _redirect(CULTOS, error=str(error))
    return _redirect(CULTOS, success="Culto guardado.")


@router.post("/users/attendance/services/{service_id}/estado")
def toggle_service_handler(request: Request, service_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CULTOS)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        row = (
            session.scalar(
                select(AttendanceService).where(
                    AttendanceService.id == int(service_id), AttendanceService.entity_id == entity_id
                )
            )
            if service_id.isdigit()
            else None
        )
        if row is None:
            return _redirect(CULTOS, error="Culto não encontrado.")
        active = not row.active
        save_service(session, entity_id=entity_id, data={"id": row.id, "active": active})
    return _redirect(CULTOS, success="Culto ativado." if active else "Culto desativado.")


# ###################################################################################
# (3) DISPOSITIVOS
# ###################################################################################


@router.post("/users/attendance/devices")
def create_device_handler(request: Request, name: str = Form("")) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, DISPOSITIVOS)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 120:
            return _redirect(DISPOSITIVOS, error="Indique o nome do dispositivo (até 120 caracteres).")
        _, token = create_device(session, entity_id=entity_id, name=clean_name)
    # Nunca no URL: o token so vive na sessao ate a pagina seguinte o mostrar (take_device_token).
    request.session[DEVICE_TOKEN_SESSION_KEY] = token
    return _redirect(DISPOSITIVOS, success="Dispositivo criado.")


@router.post("/users/attendance/devices/{device_id}/revogar")
def revoke_device_handler(request: Request, device_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, DISPOSITIVOS)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        try:
            if not device_id.isdigit():
                raise LookupError("Dispositivo não encontrado.")
            revoke_device(session, entity_id=entity_id, device_id=int(device_id))
        except LookupError as error:
            return _redirect(DISPOSITIVOS, error=str(error))
    return _redirect(DISPOSITIVOS, success="Dispositivo revogado.")


# ###################################################################################
# (4) CONFIGURACAO
# ###################################################################################


@router.post("/users/attendance/settings")
def save_settings_handler(
    request: Request,
    enabled: str = Form(""),
    absence_streak_threshold: str = Form(""),
    alert_member_ids: list[str] = Form([]),
    consent_term_text: str = Form(""),
) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CONFIGURACAO)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        threshold = absence_streak_threshold.strip()
        if not threshold.isdigit() or not 1 <= int(threshold) <= MAX_ABSENCE_STREAK:
            return _redirect(
                CONFIGURACAO, error=f"O número de cultos seguidos tem de estar entre 1 e {MAX_ABSENCE_STREAK}."
            )
        wanted = {int(v) for v in alert_member_ids if str(v).isdigit()}
        alert_ids = sorted(
            session.scalars(
                select(MemberEntity.member_id).where(
                    MemberEntity.entity_id == entity_id,
                    MemberEntity.status == "active",
                    MemberEntity.member_id.in_(wanted),
                )
            )
        ) if wanted else []
        cfg = session.get(AttendanceSettings, entity_id)
        if cfg is None:
            cfg = AttendanceSettings(entity_id=entity_id, consent_term_text="", consent_term_version=0)
            session.add(cfg)
        cfg.enabled = enabled == "1"
        cfg.absence_streak_threshold = int(threshold)
        cfg.alert_member_ids = json.dumps(alert_ids)
        term = consent_term_text.strip()
        if term != (cfg.consent_term_text or "").strip():
            update_consent_term(session, entity_id=entity_id, text=term)
        session.commit()
    return _redirect(CONFIGURACAO, success="Configuração guardada.")


# ###################################################################################
# (5) CONSENTIMENTOS
# ###################################################################################


class _BodyTooLarge(Exception):
    pass


class _InMemoryMultiPartParser(MultiPartParser):
    # O corpo nunca passa de MAX_UPLOAD_BODY, logo o ficheiro temporario nunca vai para disco.
    spool_max_size = MAX_UPLOAD_BODY


async def _limited_stream(request: Request) -> AsyncGenerator[bytes, None]:
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_UPLOAD_BODY:
            raise _BodyTooLarge()
        yield chunk


def _grant_with_photo(user: dict, entity_id: int, member_id: str, image: bytes) -> RedirectResponse:
    with SessionLocal() as session:
        if _member_link(session, entity_id, member_id) is None:
            return _redirect(CONSENTIMENTOS, error=MEMBER_NOT_FOUND)
        try:
            grant_consent(
                session, entity_id=entity_id, member_id=int(member_id), source="admin", granted_by_user_id=user["id"]
            )
            if image:
                add_member_embedding(
                    session,
                    entity_id=entity_id,
                    member_id=int(member_id),
                    image_bytes=image,
                    source="cadastro",
                    embed=get_face_engine().embed_single,
                )
        except ConsentTermMissingError:
            error = "Configure o termo de consentimento na aba Configuração."
        except MemberNotInEntityError:
            error = MEMBER_NOT_FOUND
        except NoFaceError:
            error = "Nenhum rosto detetado na foto. Use uma foto de frente e bem iluminada."
        except MultipleFacesError:
            error = "Mais de um rosto detetado na foto. Use uma foto só com o membro."
        except (InvalidImageError, FaceEngineError):
            error = "Não foi possível ler a foto. Use uma imagem JPG ou PNG."
        except (FileNotFoundError, AttendanceKeyMissingError):
            error = "Reconhecimento facial indisponível no servidor. Contacte o suporte."
        else:
            session.commit()
            return _redirect(
                CONSENTIMENTOS,
                success="Consentimento registado com foto." if image else "Consentimento registado.",
            )
        session.rollback()
        return _redirect(CONSENTIMENTOS, error=error)


@router.post("/users/attendance/consents")
async def grant_consent_handler(request: Request) -> RedirectResponse:
    """Consentimento (termo assinado) e foto opcional; a foto so existe em memoria ate virar embedding."""

    def check() -> tuple[dict, int] | RedirectResponse:
        with SessionLocal() as session:
            return _access(request, session, CONSENTIMENTOS)

    access = await run_in_threadpool(check)
    if isinstance(access, RedirectResponse):
        return access
    user, entity_id = access
    content_length = request.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > MAX_UPLOAD_BODY:
        return _redirect(CONSENTIMENTOS, error=PHOTO_TOO_LARGE)
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        return _redirect(CONSENTIMENTOS, error="Pedido inválido.")
    try:
        form = await _InMemoryMultiPartParser(request.headers, _limited_stream(request)).parse()
    except _BodyTooLarge:
        return _redirect(CONSENTIMENTOS, error=PHOTO_TOO_LARGE)
    except MultiPartException:
        return _redirect(CONSENTIMENTOS, error="Pedido inválido.")
    try:
        photo = form.get("photo")
        image = await photo.read(MAX_PHOTO_BYTES + 1) if isinstance(photo, UploadFile) else b""
        member_id = str(form.get("member_id") or "").strip()
    finally:
        await form.close()
    if len(image) > MAX_PHOTO_BYTES:
        return _redirect(CONSENTIMENTOS, error=PHOTO_TOO_LARGE)
    return await run_in_threadpool(_grant_with_photo, user, entity_id, member_id, image)


@router.post("/users/attendance/consents/bulk")
def bulk_consent_handler(request: Request, member_ids: list[str] = Form([])) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CONSENTIMENTOS)
        if isinstance(access, RedirectResponse):
            return access
        user, entity_id = access
        ids = sorted({int(v) for v in member_ids if str(v).isdigit()})
        if not ids:
            return _redirect(CONSENTIMENTOS, error="Selecione pelo menos um membro.")
        granted = 0
        try:
            for member_id in ids:
                try:
                    grant_consent(
                        session, entity_id=entity_id, member_id=member_id, source="admin", granted_by_user_id=user["id"]
                    )
                    granted += 1
                except MemberNotInEntityError:
                    continue
        except ConsentTermMissingError:
            session.rollback()
            return _redirect(CONSENTIMENTOS, error="Configure o termo de consentimento na aba Configuração.")
        session.commit()
    return _redirect(CONSENTIMENTOS, success=f"Consentimento registado para {granted} membro(s).")


@router.post("/users/attendance/members/{member_id}/revogar")
def revoke_consent_handler(request: Request, member_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CONSENTIMENTOS)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        if _member_link(session, entity_id, member_id) is None:
            return _redirect(CONSENTIMENTOS, error=MEMBER_NOT_FOUND)
        revoke_consent(session, entity_id=entity_id, member_id=int(member_id))
        session.commit()
    return _redirect(CONSENTIMENTOS, success="Consentimento revogado.")


@router.post("/users/attendance/members/{member_id}/acompanhamento")
def toggle_tracking_handler(request: Request, member_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CONSENTIMENTOS)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        link = _member_link(session, entity_id, member_id)
        if link is None:
            return _redirect(CONSENTIMENTOS, error=MEMBER_NOT_FOUND)
        link.track_attendance = not link.track_attendance
        session.commit()
    return _redirect(CONSENTIMENTOS, success="Contagem de presença atualizada.")


@router.post("/users/attendance/members/{member_id}/apagar")
def erase_member_data_handler(request: Request, member_id: str, confirm: str = Form("")) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CONSENTIMENTOS)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        if _member_link(session, entity_id, member_id) is None:
            return _redirect(CONSENTIMENTOS, error=MEMBER_NOT_FOUND)
        if confirm != "sim":
            return _redirect(CONSENTIMENTOS, error='Confirme a eliminação marcando "Confirmo" antes de apagar.')
        erase_member_attendance_data(session, entity_id=entity_id, member_id=int(member_id))
        session.commit()
    return _redirect(CONSENTIMENTOS, success="Dados de presença do membro apagados.")
