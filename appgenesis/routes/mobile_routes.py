"""API do app, versao 1. So JSON e so "Authorization: Bearer"; a sessao do site (cookie) e ignorada.

Regras e exemplos: docs/specs/api-app-v1.md
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Annotated, Any, Callable, Iterator, Literal

from fastapi import APIRouter, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.domains.auth.schemas import LoginFormInput
from appgenesis.domains.auth.use_cases import (
    LoginChoiceRequired,
    LoginFailure,
    LoginSuccess,
    execute_entity_login_choice,
    execute_login,
)
from appgenesis.models import Member, User
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.services import (
    mobile_bookstore,
    mobile_forms,
    mobile_home,
    mobile_profile,
    mobile_push,
    mobile_sessions,
    mobile_views,
)
from appgenesis.services.auth_attempts import reserve_auth_attempt
from appgenesis.services.entity_scoped_sync import mirror_member_to_entity
from appgenesis.services.profile_photo import delete_profile_photo_file, save_profile_photo_upload
from appgenesis.services.process_settings.normalizers import (
    _MENU_REQUEST_ENTITY_ID_V1,
    set_menu_request_entity_id_v1,
)
from appgenesis.services.request_cache import request_cache

MOBILE_API_PREFIX = "/api/mobile/v1"


# ###################################################################################
# (1) RESPOSTAS
# ###################################################################################
def _error(status_code: int, code: str, message: str, headers: dict[str, str] | None = None) -> HTTPException:
    return HTTPException(status_code, detail={"code": code, "message": message}, headers=headers)


class MobileRoute(APIRoute):
    """Erros sempre no mesmo formato e nenhuma resposta em cache."""

    def get_route_handler(self) -> Callable[[Request], Any]:
        handler = super().get_route_handler()

        async def wrapped(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError:
                # A resposta padrao repete o que foi enviado (incluindo a palavra-passe).
                response = JSONResponse(
                    {"detail": {"code": "PEDIDO_INVALIDO", "message": "O pedido está incompleto ou inválido."}},
                    status_code=422,
                )
            except mobile_forms.MobileFormError as error:
                response = JSONResponse(
                    {"detail": {"code": error.code, "message": error.message}}, status_code=error.status_code
                )
            except HTTPException as error:
                # Servicos partilhados com o site respondem so com texto: aqui leva sempre codigo.
                detail = error.detail if isinstance(error.detail, dict) else {
                    "code": "PEDIDO_RECUSADO", "message": str(error.detail)}
                response = JSONResponse({"detail": detail}, status_code=error.status_code, headers=error.headers)
            response.headers["Cache-Control"] = "no-store"
            return response

        return wrapped


router = APIRouter(prefix=MOBILE_API_PREFIX, tags=["mobile"], route_class=MobileRoute)


# ###################################################################################
# (2) PEDIDO AUTENTICADO
# ###################################################################################
def require_actor(request: Request, session: Session) -> mobile_sessions.MobileActor:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    actor = mobile_sessions.authenticate_access_token(session, token.strip()) if scheme.lower() == "bearer" else None
    if actor is None:
        raise _error(401, "SESSAO_TERMINADA", "Entre novamente.", {"WWW-Authenticate": "Bearer"})
    return actor


@contextmanager
def _authenticated(request: Request) -> Iterator[tuple[Session, mobile_sessions.MobileActor]]:
    with request_cache(), SessionLocal() as session:
        actor = require_actor(request, session)
        # O middleware le a entidade do cookie; aqui vale a do token.
        context_token = set_menu_request_entity_id_v1(actor.entity_id)
        try:
            yield session, actor
        finally:
            _MENU_REQUEST_ENTITY_ID_V1.reset(context_token)


# ###################################################################################
# (3) LOGIN
# ###################################################################################
class DeviceInput(BaseModel):
    name: str = Field("", max_length=200)
    platform: str = Field("", max_length=50)
    app_version: str = Field("", max_length=50)


class LoginInput(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=1024)
    login_directory: str = Field("", max_length=100)
    device: DeviceInput = DeviceInput()


class ChooseEntityInput(BaseModel):
    token: str = Field(max_length=20000)
    entity_id: int
    entity_user_id: int
    device: DeviceInput = DeviceInput()


class RefreshInput(BaseModel):
    refresh_token: str = Field(max_length=200)


class _NoSiteSession:
    """execute_login so usa a sessao do pedido para saber se ja ha login no site: no app nunca ha."""

    def __init__(self) -> None:
        self.session: dict[str, Any] = {}


def _tokens(tokens: mobile_sessions.MobileTokens) -> dict[str, Any]:
    return {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "token_type": "Bearer",
        "expires_in": tokens.expires_in,
    }


def _member_for(session: Session, actor: mobile_sessions.MobileActor) -> Member | None:
    return session.scalar(select(Member).join(User, User.member_id == Member.id).where(User.id == actor.user_id))


def _profile(actor: mobile_sessions.MobileActor, photo_url: str = "") -> dict[str, Any]:
    return {
        "user": {
            "id": actor.entity_user_id,
            "name": actor.full_name,
            "email": actor.login_email,
            "photo_url": photo_url,
        },
        "entity": {"id": actor.entity_id, "name": actor.entity_name, "logo_url": actor.entity_logo_url},
    }


def _photo_url(session: Session, actor: mobile_sessions.MobileActor) -> str:
    member = _member_for(session, actor)
    return str(member.photo_url or "") if member else ""


def _login_response(session: Session, result: Any, device: DeviceInput) -> dict[str, Any]:
    if isinstance(result, LoginChoiceRequired):
        return {"status": "escolher_entidade", "token": result.token, "entities": result.choices}
    if isinstance(result, LoginFailure):
        raise _error(result.status_code, "LOGIN_RECUSADO", result.error)
    assert isinstance(result, LoginSuccess)
    tokens, actor = mobile_sessions.open_mobile_session(session, result, device.model_dump())
    if actor is None:
        raise _error(403, "LOGIN_RECUSADO", "Não tem permissão para entrar nesta entidade.")
    return {"status": "ok", **_tokens(tokens), **_profile(actor, _photo_url(session, actor))}


@router.post("/auth/login")
def mobile_login(request: Request, data: LoginInput) -> dict[str, Any]:
    with SessionLocal() as session:
        # Mesmo limite de tentativas do login do site, na mesma contagem.
        reservation = reserve_auth_attempt(session, request, "login", data.email)
        if reservation.retry_after is not None:
            raise _error(
                429, "DEMASIADAS_TENTATIVAS", "Demasiadas tentativas. Aguarde antes de tentar novamente.",
                {"Retry-After": str(reservation.retry_after)},
            )
        form = LoginFormInput(
            email=data.email, password=data.password, entity_id="", login_mode="login",
            login_directory=data.login_directory,
        )
        result = execute_login(session, _NoSiteSession(), form)
        response = _login_response(session, result, data.device)
        reservation.release_account(session)
        return response


@router.post("/auth/choose-entity")
def mobile_choose_entity(data: ChooseEntityInput) -> dict[str, Any]:
    with SessionLocal() as session:
        result = execute_entity_login_choice(session, data.token, data.entity_id, data.entity_user_id)
        return _login_response(session, result, data.device)


@router.post("/auth/refresh")
def mobile_refresh(data: RefreshInput) -> dict[str, Any]:
    with SessionLocal() as session:
        tokens = mobile_sessions.rotate_refresh_token(session, data.refresh_token)
        if tokens is None:
            raise _error(401, "SESSAO_TERMINADA", "Entre novamente.")
        return _tokens(tokens)


@router.post("/auth/logout")
def mobile_logout(data: RefreshInput) -> dict[str, Any]:
    with SessionLocal() as session:
        if not mobile_sessions.close_with_refresh_token(session, data.refresh_token):
            raise _error(401, "SESSAO_TERMINADA", "Entre novamente.")
        return {"status": "ok"}


# ###################################################################################
# (4) CONTA E APARELHOS
# ###################################################################################
@router.get("/me")
def mobile_me(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return _profile(actor, _photo_url(session, actor))


def _store_photo(session: Session, actor: mobile_sessions.MobileActor, photo_url: str) -> None:
    """Mesma gravação do site: foto na pessoa e espelho na pessoa desta entidade."""
    member = _member_for(session, actor)
    if member is None:
        raise _error(404, "SEM_PESSOA", "Esta conta não tem pessoa associada.")
    delete_profile_photo_file(member.photo_url)
    member.photo_url = photo_url or None
    mirror_member_to_entity(session, member, actor.entity_id, actor.login_email, actor.login_email)
    session.commit()


@router.post("/me/photo")
def mobile_set_photo(request: Request, foto: UploadFile = File(...)) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        url, photo_error = save_profile_photo_upload(foto)
        if photo_error:
            raise _error(400, "FOTO_INVALIDA", photo_error)
        if not url:
            raise _error(400, "FOTO_EM_FALTA", "Escolha uma foto.")
        _store_photo(session, actor, url)
        return {"status": "ok", "photo_url": url}


@router.delete("/me/photo")
def mobile_remove_photo(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        _store_photo(session, actor, "")
        return {"status": "ok", "photo_url": ""}


@router.get("/devices")
def mobile_devices(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return {"devices": mobile_sessions.list_devices(session, actor)}


@router.post("/devices/{device_id}/revoke")
def mobile_revoke_device(request: Request, device_id: str) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        if not mobile_sessions.revoke_device(session, actor, device_id):
            raise _error(404, "NAO_ENCONTRADO", "Aparelho não encontrado.")
        return {"status": "ok"}


# ###################################################################################
# (5) MENUS E REGISTOS: LER
# ###################################################################################
# ###################################################################################
# (4b) NOTIFICAÇÕES PUSH: TOKEN E INTERRUPTOR
# ###################################################################################
class PushTokenInput(BaseModel):
    token: str = Field(max_length=200)


class PushSettingInput(BaseModel):
    enabled: bool


@router.post("/push/token")
def mobile_push_register(request: Request, data: PushTokenInput) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        if not mobile_push.register_device_token(session, actor, data.token):
            raise _error(400, "TOKEN_INVALIDO", "Token de notificações inválido.")
        return {"status": "ok", "enabled": True}


@router.get("/push/setting")
def mobile_push_status(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return mobile_push.device_push_status(session, actor)


@router.post("/push/setting")
def mobile_push_setting(request: Request, data: PushSettingInput) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        if not mobile_push.set_device_enabled(session, actor, data.enabled):
            raise _error(404, "SEM_TOKEN", "Este aparelho ainda não tem notificações registadas.")
        return {"status": "ok", "enabled": data.enabled}


@router.get("/menus")
def mobile_menus(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return {"menus": mobile_views.list_app_menus(session, actor)}


@router.get("/menus/{menu_key}/records")
def mobile_records(
    request: Request,
    menu_key: str,
    tab: str = Query("", max_length=120),
    state: str = Query("", max_length=20),
    q: str = Query("", max_length=120),
    limit: int = Query(50, ge=1, le=mobile_views.MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        result = mobile_views.list_app_records(
            session, actor, menu_key, tab=tab, state=state, query=q, limit=limit, offset=offset
        )
        if result is None:
            raise _error(404, "NAO_ENCONTRADO", "Menu não disponível no aplicativo.")
        return result


@router.get("/menus/{menu_key}/records/{record_id}")
def mobile_record(request: Request, menu_key: str, record_id: str) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        result = mobile_views.get_app_record(session, actor, menu_key, record_id)
        if result is None:
            raise _error(404, "NAO_ENCONTRADO", "Registo não encontrado.")
        return result


# ###################################################################################
# (5B) INICIO: OS CARTOES DO HOME DO SITE
# ###################################################################################
class HomeActionInput(BaseModel):
    action: Literal["answer", "accept", "seen_swap", "seen_absence"]
    menu: str = Field(max_length=120)
    record_id: str = Field(max_length=64)
    answer: str = Field("", max_length=255)


@router.get("/home")
def mobile_home_cards(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        # campaigns: o que a app mostra num aviso ao abrir. As mesmas ficam num cartao.
        cards = mobile_home.list_home_cards(session, actor)
        return {
            "cards": cards,
            "bell": mobile_home.bell_for(session, actor, cards),
            "campaigns": mobile_bookstore.campaigns_view(session, actor.entity_id),
        }


@router.post("/home/actions")
def mobile_home_action(request: Request, data: HomeActionInput) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        message = mobile_home.run_home_action(
            session, actor, action=data.action, menu_key=data.menu, record_id=data.record_id, answer=data.answer,
        )
        return {"message": message, "record_id": data.record_id}


class CheckinInput(BaseModel):
    token: str = Field(min_length=1, max_length=120)


@router.post("/bookstore/checkin")
def mobile_bookstore_checkin(request: Request, data: CheckinInput) -> dict[str, Any]:
    """A pessoa leu o QR do ponto de venda. docs/specs/livraria-pontos-v1.md"""
    with _authenticated(request) as (session, actor):
        try:
            return mobile_bookstore.check_in(session, actor, data.token)
        except CatalogError as error:
            raise _error(409, "CHECKIN_RECUSADO", str(error)) from error


# ###################################################################################
# (6) MENUS E REGISTOS: CRIAR, EDITAR, ESTADO E ELIMINAR
# ###################################################################################
FieldKey = Annotated[str, Field(max_length=120)]
FieldValue = Annotated[str, Field(max_length=mobile_forms.LONGTEXT_MAX)]
FieldValues = Annotated[dict[FieldKey, FieldValue], Field(max_length=300)]


class FormInput(BaseModel):
    record_id: str = Field("", max_length=64)
    tab: str = Field("", max_length=120)
    values: FieldValues = {}


class CreateInput(BaseModel):
    tab: str = Field(max_length=120)
    values: FieldValues


class UpdateInput(BaseModel):
    values: FieldValues


class StateInput(BaseModel):
    state: Literal["ativo", "inativo"]


@router.post("/menus/{menu_key}/form")
def mobile_form(request: Request, menu_key: str, data: FormInput) -> dict[str, Any]:
    """Campos e opcoes para os valores atuais. Nao grava nada; e POST para os valores nao irem no endereco."""
    with _authenticated(request) as (session, actor):
        return mobile_forms.get_app_form(
            session, actor, menu_key, record_id=data.record_id, tab=data.tab, values=data.values
        )


@router.post("/menus/{menu_key}/records")
def mobile_create_record(request: Request, menu_key: str, data: CreateInput) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return mobile_forms.save_app_record(session, actor, menu_key, tab=data.tab, values=data.values)


@router.post("/menus/{menu_key}/records/{record_id}")
def mobile_update_record(request: Request, menu_key: str, record_id: str, data: UpdateInput) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return mobile_forms.save_app_record(session, actor, menu_key, record_id=record_id, values=data.values)


@router.post("/menus/{menu_key}/records/{record_id}/state")
def mobile_record_state(request: Request, menu_key: str, record_id: str, data: StateInput) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return mobile_forms.set_app_record_state(session, actor, menu_key, record_id, data.state)


@router.post("/menus/{menu_key}/records/{record_id}/delete")
def mobile_delete_record(request: Request, menu_key: str, record_id: str) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        return mobile_forms.delete_app_record(session, actor, menu_key, record_id)


# ###################################################################################
# (7) MEUS DADOS
# ###################################################################################
class ProfileFormInput(BaseModel):
    tab: str = Field("", max_length=120)
    values: FieldValues = {}


class GroupRowInput(BaseModel):
    id: str = Field("", max_length=20)
    values: FieldValues = {}


class ProfileInput(BaseModel):
    tab: str = Field(max_length=120)
    values: FieldValues = {}
    groups: Annotated[dict[FieldKey, Annotated[list[GroupRowInput], Field(max_length=100)]], Field(max_length=50)] = {}


@router.post("/me/form")
def mobile_profile_form(request: Request, data: ProfileFormInput) -> dict[str, Any]:
    """Uma aba de Meus dados para os valores atuais. Nao grava nada."""
    with _authenticated(request) as (session, actor):
        return mobile_profile.get_app_profile_form(session, actor, tab=data.tab, values=data.values)


@router.post("/me/data")
def mobile_profile_save(request: Request, data: ProfileInput) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        groups = {key: [row.model_dump() for row in rows] for key, rows in data.groups.items()}
        return mobile_profile.save_app_profile(session, actor, tab=data.tab, values=data.values, groups=groups)
