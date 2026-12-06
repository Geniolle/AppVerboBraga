"""Presencas: formularios de administracao (so admin da entidade; suporte em modo leitura nao altera)
e consentimento do proprio membro em "Meu perfil" (secao 7)."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timezone
from typing import AsyncGenerator
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette import status
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from appgenesis.db.session import SessionLocal
from appgenesis.models.attendance import AttendanceOccurrence, AttendanceService, AttendanceSettings, OpenFace
from appgenesis.models.member import MemberEntity
from appgenesis.services.attendance_consent import (
    ConsentRequiredError,
    ConsentTermMissingError,
    MemberNotInEntityError,
    add_member_embedding,
    erase_member_attendance_data,
    get_active_consent,
    get_face_engine,
    grant_consent,
    revoke_consent,
    update_consent_term,
)
from appgenesis.services.attendance_alerts import entity_admin_member_ids
from appgenesis.services.attendance_crypto import AttendanceKeyMissingError
from appgenesis.services.attendance_devices import create_device, revoke_device
from appgenesis.services.attendance_open_faces import associate_open_face, ignore_open_face
from appgenesis.services.attendance_face_engine import (
    MAX_IMAGE_BYTES,
    FaceEngineError,
    InvalidImageError,
    MultipleFacesError,
    NoFaceError,
)
from appgenesis.services.attendance_page import (
    DEVICE_TOKEN_SESSION_KEY,
    count_member_embeddings,
    my_member_id,
    parse_id,
)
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
RELATORIO = "presencas-relatorio-card"
ROSTOS = "presencas-rostos-card"

MAX_PHOTO_BYTES = MAX_IMAGE_BYTES
MAX_UPLOAD_BODY = MAX_PHOTO_BYTES + 64 * 1024
MAX_ABSENCE_STREAK = 52
MEMBER_NOT_FOUND = "Membro não encontrado nesta entidade."
PHOTO_TOO_LARGE = "A foto excede 10 MB."
MAX_SERVICE_NAME = 120
OPEN_FACE_NOT_FOUND = "Rosto em aberto não encontrado."
OCCURRENCE_NOT_FOUND = "Ocorrência não encontrada."
CONSENT_MISSING = (
    "O membro não tem consentimento biométrico ativo. Registe o consentimento na aba Consentimentos "
    "antes de associar; o rosto continua em aberto."
)


def _redirect(target: str, success: str = "", error: str = "", occurrence: int | None = None) -> RedirectResponse:
    query = {"menu": "presencas", "target": target}
    if occurrence is not None:
        query["occurrence"] = str(occurrence)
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
    # Inclui vinculos inativos: o ex-membro com dados de presenca ainda pode ser apagado (RGPD).
    clean_id = parse_id(member_id)
    if clean_id is None:
        return None
    return session.scalar(
        select(MemberEntity).where(MemberEntity.entity_id == entity_id, MemberEntity.member_id == clean_id)
    )


# ###################################################################################
# (2) CULTOS
# ###################################################################################


def _parse_service_form(fields: dict[str, str]) -> dict:
    weekday = fields["weekday"].strip()
    service_date = fields["service_date"].strip()
    if weekday and parse_id(weekday) is None:
        raise ValueError("Dia da semana inválido.")
    if len(fields["name"].strip()) > MAX_SERVICE_NAME:
        raise ValueError(f"O nome do culto pode ter até {MAX_SERVICE_NAME} caracteres.")
    try:
        data = {
            "name": fields["name"],
            "weekday": parse_id(weekday) if weekday else None,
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
                data["id"] = parse_id(service_id)
                if data["id"] is None:
                    raise LookupError("Culto não encontrado.")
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
        clean_id = parse_id(service_id)
        row = (
            session.scalar(
                select(AttendanceService).where(AttendanceService.id == clean_id, AttendanceService.entity_id == entity_id)
            )
            if clean_id is not None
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
            clean_id = parse_id(device_id)
            if clean_id is None:
                raise LookupError("Dispositivo não encontrado.")
            revoke_device(session, entity_id=entity_id, device_id=clean_id)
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
        threshold = parse_id(absence_streak_threshold)
        if threshold is None or not 1 <= threshold <= MAX_ABSENCE_STREAK:
            return _redirect(
                CONFIGURACAO, error=f"O número de cultos seguidos tem de estar entre 1 e {MAX_ABSENCE_STREAK}."
            )
        wanted = {v for v in map(parse_id, alert_member_ids) if v is not None}
        active = session.scalars(
            select(MemberEntity.member_id).where(
                MemberEntity.entity_id == entity_id,
                MemberEntity.status == "active",
                MemberEntity.member_id.in_(wanted),
            )
        ).all() if wanted else []
        # So admins da entidade: o alerta leva um link para o relatorio, que so eles conseguem abrir.
        alert_ids = sorted(entity_admin_member_ids(session, entity_id=entity_id, member_ids=active))
        cfg = session.get(AttendanceSettings, entity_id)
        if cfg is None:
            cfg = AttendanceSettings(entity_id=entity_id, consent_term_text="", consent_term_version=0)
            session.add(cfg)
            # SessionLocal tem autoflush=False: sem flush, update_consent_term nao ve esta linha e insere outra.
            session.flush()
        cfg.enabled = enabled == "1"
        cfg.absence_streak_threshold = threshold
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


async def _read_photo_upload(request: Request) -> tuple[str, bytes] | str:
    """(member_id do formulario, foto) lidos so em memoria; str = mensagem de erro."""
    content_length = request.headers.get("content-length", "")
    if content_length.isascii() and content_length.isdigit() and int(content_length) > MAX_UPLOAD_BODY:
        return PHOTO_TOO_LARGE
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        return "Pedido inválido."
    try:
        form = await _InMemoryMultiPartParser(request.headers, _limited_stream(request)).parse()
    except _BodyTooLarge:
        return PHOTO_TOO_LARGE
    except MultiPartException:
        return "Pedido inválido."
    try:
        photo = form.get("photo")
        image = await photo.read(MAX_PHOTO_BYTES + 1) if isinstance(photo, UploadFile) else b""
        member_id = str(form.get("member_id") or "").strip()
    finally:
        await form.close()
    if len(image) > MAX_PHOTO_BYTES:
        return PHOTO_TOO_LARGE
    return member_id, image


def _grant_and_embed(
    session: Session, *, entity_id: int, member_id: int, source: str, user_id: int, image: bytes, term_missing: str
) -> str:
    """Consentimento e, com foto, embedding na mesma transacao. Devolve "" (gravado) ou o erro (nada gravado)."""
    try:
        grant_consent(session, entity_id=entity_id, member_id=member_id, source=source, granted_by_user_id=user_id)
        if image:
            add_member_embedding(
                session,
                entity_id=entity_id,
                member_id=member_id,
                image_bytes=image,
                source="cadastro",
                embed=get_face_engine().embed_single,
            )
    except ConsentTermMissingError:
        error = term_missing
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
        return ""
    session.rollback()
    return error


def _grant_with_photo(user: dict, entity_id: int, member_id: str, image: bytes) -> RedirectResponse:
    with SessionLocal() as session:
        if _member_link(session, entity_id, member_id) is None:
            return _redirect(CONSENTIMENTOS, error=MEMBER_NOT_FOUND)
        error = _grant_and_embed(
            session, entity_id=entity_id, member_id=int(member_id), source="admin", user_id=user["id"], image=image,
            term_missing="Configure o termo de consentimento na aba Configuração.",
        )
    if error:
        return _redirect(CONSENTIMENTOS, error=error)
    return _redirect(CONSENTIMENTOS, success="Consentimento registado com foto." if image else "Consentimento registado.")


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
    upload = await _read_photo_upload(request)
    if isinstance(upload, str):
        return _redirect(CONSENTIMENTOS, error=upload)
    member_id, image = upload
    return await run_in_threadpool(_grant_with_photo, user, entity_id, member_id, image)


@router.post("/users/attendance/consents/bulk")
def bulk_consent_handler(request: Request, member_ids: list[str] = Form([])) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, CONSENTIMENTOS)
        if isinstance(access, RedirectResponse):
            return access
        user, entity_id = access
        ids = sorted({v for v in map(parse_id, member_ids) if v is not None})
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


# ###################################################################################
# (6) RELATORIO E ROSTOS EM ABERTO
# ###################################################################################


def _open_face_occurrence(session: Session, entity_id: int, open_face_id: str) -> int | None:
    clean_id = parse_id(open_face_id)
    if clean_id is None:
        return None
    return session.scalar(
        select(OpenFace.occurrence_id).where(
            OpenFace.id == clean_id, OpenFace.entity_id == entity_id, OpenFace.status == "aberto"
        )
    )


@router.post("/users/attendance/open-faces/{open_face_id}/associate")
def associate_open_face_handler(request: Request, open_face_id: str, member_id: str = Form("")) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, ROSTOS)
        if isinstance(access, RedirectResponse):
            return access
        user, entity_id = access
        occurrence_id = _open_face_occurrence(session, entity_id, open_face_id)
        if occurrence_id is None:
            return _redirect(ROSTOS, error=OPEN_FACE_NOT_FOUND)
        clean_member_id = parse_id(member_id)
        if clean_member_id is None:
            return _redirect(ROSTOS, error="Escolha o membro.", occurrence=occurrence_id)
        try:
            associate_open_face(
                session, entity_id=entity_id, open_face_id=int(open_face_id), member_id=clean_member_id,
                actor_user_id=user["id"],
            )
        except ConsentRequiredError:
            error = CONSENT_MISSING
        except MemberNotInEntityError:
            error = MEMBER_NOT_FOUND
        except LookupError:
            error = OPEN_FACE_NOT_FOUND
        else:
            return _redirect(ROSTOS, success="Rosto associado ao membro.", occurrence=occurrence_id)
        session.rollback()
        return _redirect(ROSTOS, error=error, occurrence=occurrence_id)


@router.post("/users/attendance/open-faces/{open_face_id}/ignore")
def ignore_open_face_handler(request: Request, open_face_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, ROSTOS)
        if isinstance(access, RedirectResponse):
            return access
        user, entity_id = access
        occurrence_id = _open_face_occurrence(session, entity_id, open_face_id)
        if occurrence_id is None:
            return _redirect(ROSTOS, error=OPEN_FACE_NOT_FOUND)
        try:
            ignore_open_face(session, entity_id=entity_id, open_face_id=int(open_face_id), actor_user_id=user["id"])
        except LookupError:
            return _redirect(ROSTOS, error=OPEN_FACE_NOT_FOUND, occurrence=occurrence_id)
    return _redirect(ROSTOS, success="Rosto ignorado.", occurrence=occurrence_id)


@router.post("/users/attendance/occurrences/{occurrence_id}/review-completed")
def review_completed_handler(request: Request, occurrence_id: str) -> RedirectResponse:
    with SessionLocal() as session:
        access = _access(request, session, RELATORIO)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id = access
        clean_id = parse_id(occurrence_id)
        exists = clean_id is not None and session.scalar(
            select(AttendanceOccurrence.id).where(
                AttendanceOccurrence.id == clean_id, AttendanceOccurrence.entity_id == entity_id
            )
        )
        if not exists:
            return _redirect(RELATORIO, error=OCCURRENCE_NOT_FOUND)
        # Atomico: dois cliques (ou o job) nao sobrescrevem a hora da primeira conclusao.
        result = session.execute(
            update(AttendanceOccurrence)
            .where(
                AttendanceOccurrence.id == clean_id,
                AttendanceOccurrence.entity_id == entity_id,
                AttendanceOccurrence.status == "em_revisao",
                AttendanceOccurrence.review_completed_at.is_(None),
            )
            .values(review_completed_at=datetime.now(timezone.utc))
        )
        session.commit()
    if result.rowcount != 1:
        return _redirect(
            RELATORIO, error="A revisão só pode ser concluída uma vez, com o relatório em revisão.", occurrence=clean_id
        )
    return _redirect(RELATORIO, success="Revisão concluída.", occurrence=clean_id)


# ###################################################################################
# (7) MEU PERFIL: CONSENTIMENTO DO PROPRIO MEMBRO
# ###################################################################################

MY_CONSENT_ANCHOR = "perfil-reconhecimento-facial"


def _profile_redirect(success: str = "", error: str = "") -> RedirectResponse:
    query = {"menu": "meu_perfil", "target": "#perfil-pessoal-card"}
    if success:
        query["attendance_success"] = success
    if error:
        query["attendance_error"] = error
    return RedirectResponse(
        url="/users/new?" + urlencode(query) + "#" + MY_CONSENT_ANCHOR, status_code=status.HTTP_303_SEE_OTHER
    )


def _self_access(
    request: Request, session: Session, *, active_only: bool = True
) -> tuple[dict, int, int] | RedirectResponse:
    """Qualquer utilizador sobre o seu proprio membro; o member_id nunca vem do formulario.
    Revogar aceita vinculo inativo (active_only=False); aceitar exige vinculo ativo."""
    user = get_current_user(request, session)
    if user is None:
        return _login_redirect()
    entity_id = get_session_entity_id(request)
    if request.session.get("support_link_entity_id") is not None or (
        entity_id is not None
        and get_user_entity_permissions(session, user["id"], user["login_email"], entity_id).get("support_read_only")
    ):
        return _profile_redirect(error="Acesso de suporte: não é possível alterar o consentimento de um membro.")
    member_id = my_member_id(session, user_id=user["id"], entity_id=entity_id, active_only=active_only)
    if member_id is None:
        return _profile_redirect(
            error="O seu utilizador não está associado a um membro ativo desta entidade."
            if active_only
            else "O seu utilizador não está associado a um membro desta entidade."
        )
    return user, entity_id, member_id


def _grant_my_consent(user: dict, entity_id: int, member_id: int, image: bytes) -> RedirectResponse:
    with SessionLocal() as session:
        cfg = session.get(AttendanceSettings, entity_id)
        if cfg is None or not cfg.enabled:
            return _profile_redirect(error="O reconhecimento facial não está ativo nesta entidade.")
        error = _grant_and_embed(
            session, entity_id=entity_id, member_id=member_id, source="self", user_id=user["id"], image=image,
            term_missing="O termo de consentimento ainda não está disponível nesta entidade.",
        )
    if error:
        return _profile_redirect(error=error)
    return _profile_redirect(success="Consentimento registado com selfie." if image else "Consentimento registado.")


@router.post("/users/attendance/my-consent")
async def grant_my_consent_handler(request: Request) -> RedirectResponse:
    """Aceitar o termo em "Meu perfil", com selfie opcional (so em memoria ate virar embedding)."""

    def check() -> tuple[dict, int, int] | RedirectResponse:
        with SessionLocal() as session:
            return _self_access(request, session)

    access = await run_in_threadpool(check)
    if isinstance(access, RedirectResponse):
        return access
    user, entity_id, member_id = access
    upload = await _read_photo_upload(request)
    if isinstance(upload, str):
        return _profile_redirect(error=upload)
    _, image = upload  # member_id do formulario ignorado: so o proprio membro
    return await run_in_threadpool(_grant_my_consent, user, entity_id, member_id, image)


@router.post("/users/attendance/my-consent/revoke")
def revoke_my_consent_handler(request: Request) -> RedirectResponse:
    with SessionLocal() as session:
        access = _self_access(request, session, active_only=False)
        if isinstance(access, RedirectResponse):
            return access
        _, entity_id, member_id = access
        if get_active_consent(session, entity_id=entity_id, member_id=member_id) is None and not count_member_embeddings(
            session, entity_id=entity_id, member_id=member_id
        ):
            return _profile_redirect(error="Não existe consentimento ativo.")
        revoke_consent(session, entity_id=entity_id, member_id=member_id)
        session.commit()
    return _profile_redirect(success="Consentimento revogado. As suas assinaturas faciais foram apagadas.")
