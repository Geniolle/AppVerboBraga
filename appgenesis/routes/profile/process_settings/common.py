# ###################################################################################
# HELPERS PARTILHADOS PELOS HANDLERS DE PROCESS-SETTINGS (Fase 8)
# ###################################################################################

import functools
import inspect
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import Request
from fastapi.responses import RedirectResponse
from starlette.status import HTTP_302_FOUND, HTTP_303_SEE_OTHER

from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.access_filter import MENU_SESSOES_KEY_V1, can_act_on_menu_v1
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.process_settings.normalizers import (
    active_owner_entity_id_v1,
    menu_row_entity_id_v1,
    resolve_menu_key_alias,
)



def _sanitize_users_new_settings_return_url_v1(
    raw_return_url: object,
    extra_params: dict[str, object] | None = None,
) -> str:
    clean_return_url = str(raw_return_url or "").strip()

    if not clean_return_url:
        return ""

    try:
        parsed_url = urlsplit(clean_return_url)
    except Exception:
        return ""

    if parsed_url.scheme or parsed_url.netloc:
        return ""

    path = parsed_url.path or "/users/new"

    if path != "/users/new":
        return ""

    query_params = dict(parse_qsl(parsed_url.query, keep_blank_values=True))

    # Campos de identidade do editor (menu, target, settings_edit_key, etc.) sao sempre
    # autoritativos a partir do chamador: se o chamador passa "" e' porque quer limpar o
    # contexto de edicao (ex.: ao sair do editor apos gravar), nao herdar o valor antigo
    # que veio no return_url capturado no momento do submit.
    for raw_key, raw_value in (extra_params or {}).items():
        clean_key = str(raw_key or "").strip()

        if not clean_key:
            continue

        clean_value = str(raw_value or "").strip()

        if clean_value:
            query_params[clean_key] = clean_value
        else:
            query_params.pop(clean_key, None)

    query_string = urlencode(query_params)

    # O fragment final acompanha o "target" resolvido (mesma fonte de verdade usada pelo
    # servidor para decidir qual card mostrar), nunca o fragment estatico do return_url --
    # caso contrario o card do editor pode permanecer "ativo" mesmo depois do target mudar.
    resolved_target = query_params.get("target", "")
    fragment = (
        f"#{resolved_target}"
        if resolved_target
        else (f"#{parsed_url.fragment}" if parsed_url.fragment else "")
    )

    return f"{path}?{query_string}{fragment}" if query_string else f"{path}{fragment}"


# Alvo exclusivo do editor de processo. Outros cards continuam a usar os seus proprios
# destinos de retorno no template e nos respetivos handlers.
_SETTINGS_MENU_EDITOR_STAY_TARGET_V1 = "settings-menu-edit-card"


def _build_settings_redirect_url(
    error_message: str = "",
    success_message: str = "",
    redirect_menu: str = "administrativo",
    redirect_target: str = "#admin-account-status-card",
    settings_edit_key: str = "",
    settings_action: str = "",
    settings_tab: str = "",
    return_url: str = "",
) -> str:
    safe_return_url = _sanitize_users_new_settings_return_url_v1(
        return_url,
        {
            "error": error_message,
            "success": success_message,
            "menu": redirect_menu,
            "target": str(redirect_target or "").lstrip("#"),
            "settings_edit_key": settings_edit_key,
            "settings_action": settings_action,
            "settings_tab": settings_tab,
            # Marca este redirect como a URL final autoritativa do backend, para que
            # return_after_save.js (isBackendPostSaveReturnUrl) nao aplique a heuristica
            # de navegacao corretiva e reabra o editor com o contexto antigo do submit.
            "appgenesis_after_save": "1",
        },
    )

    if safe_return_url:
        return safe_return_url

    params = []
    if error_message:
        params.append(f"error={error_message}")
    if success_message:
        params.append(f"success={success_message}")
    if redirect_menu:
        params.append(f"menu={redirect_menu}")
    if redirect_target:
        params.append(f"target={redirect_target.lstrip('#')}")
    if settings_edit_key:
        params.append(f"settings_edit_key={settings_edit_key}")
    if settings_action:
        params.append(f"settings_action={settings_action}")
    if settings_tab:
        params.append(f"settings_tab={settings_tab}")
    params.append("appgenesis_after_save=1")
    return f"/users/new?{chr(38).join(params)}"


# ###################################################################################
# (SETTINGS_MENU_EDITOR_STAY_REDIRECT_V1) PERMANECER NO PROCESSO E NA ABA EM EDICAO
# ###################################################################################


def _build_settings_editor_stay_redirect_url_v1(
    *,
    success_message: str,
    redirect_menu: str,
    settings_edit_key: str,
    settings_tab: str,
    return_url: str = "",
) -> str:
    return _build_settings_redirect_url(
        success_message=success_message,
        redirect_menu=redirect_menu,
        redirect_target=_SETTINGS_MENU_EDITOR_STAY_TARGET_V1,
        settings_edit_key=settings_edit_key,
        settings_action="edit",
        settings_tab=settings_tab,
        return_url=return_url,
    )


def _require_menu_settings_owner_v1(
    session,
    request: Request,
    redirect_menu: str,
    redirect_target: str,
    settings_edit_key: str = "",
    settings_action: str = "edit",
    settings_tab: str = "geral",
    return_url: str = "",
) -> RedirectResponse | None:
    current_user = get_current_user(request, session)

    if current_user is None:
        return RedirectResponse(
            url="/login?error=Efetue login para continuar.",
            status_code=HTTP_302_FOUND,
        )

    if not can_act_on_menu_v1(session, user_id=current_user["id"], entity_id=get_session_entity_id(request), menu_key=MENU_SESSOES_KEY_V1, action="editar"):
        return RedirectResponse(
            url=_build_settings_redirect_url(
                error_message="Sem permissão para alterar definições do menu.",
                redirect_menu=redirect_menu,
                redirect_target=redirect_target,
                settings_edit_key=settings_edit_key,
                settings_action=settings_action,
                settings_tab=settings_tab,
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )

    selected_entity_id = get_session_entity_id(request)

    if not can_act_on_menu_v1(
        session,
        user_id=current_user["id"],
        entity_id=selected_entity_id,
        menu_key=MENU_SESSOES_KEY_V1,
        action="editar",
    ):
        return RedirectResponse(
            url=_build_settings_redirect_url(
                error_message="Sem permissão para alterar definições do menu.",
                redirect_menu=redirect_menu,
                redirect_target=redirect_target,
                settings_edit_key=settings_edit_key,
                settings_action=settings_action,
                settings_tab=settings_tab,
                return_url=return_url,
            ),
            status_code=HTTP_303_SEE_OTHER,
        )

    return None


# ###################################################################################
# (DEFAULT_MENU_GUARD_V1) UM MENU DEFAULT SO E GRAVADO PELA ENTIDADE OWNER
# ###################################################################################

DEFAULT_MENU_MESSAGE_V1 = (
    "Este menu é Default, criado pela entidade Owner. Só ela o pode alterar. "
    "A sua entidade pode configurar os menus que criou."
)
OTHER_ENTITY_MENU_MESSAGE_V1 = "Este menu pertence a outra entidade. Só ela o pode alterar."


def _menu_write_error_v1(session, request, handler_globals, menu_key: str, *, fields: bool) -> str:
    """Motivo para recusar a gravacao, ou "". `fields`: a rota grava so campos/listas, que a entidade pode ter locais."""
    current_user = handler_globals.get("get_current_user", get_current_user)(request, session)
    entity_id = handler_globals.get("get_session_entity_id", get_session_entity_id)(request)
    # Sem login ou sem permissao de editar: o handler recusa com a sua mensagem.
    if current_user is None or entity_id is None or not handler_globals.get("can_act_on_menu_v1", can_act_on_menu_v1)(
        session, user_id=current_user["id"], entity_id=entity_id, menu_key=MENU_SESSOES_KEY_V1, action="editar"
    ):
        return ""
    owner_id = active_owner_entity_id_v1(session)
    if owner_id is None or int(entity_id) == int(owner_id):
        return ""
    row_entity_id = menu_row_entity_id_v1(session, menu_key, local_fields=fields)
    if row_entity_id is None or int(row_entity_id) == int(entity_id):
        return ""
    # Gestor da Owner com vinculo proprio nesta entidade: mantem o que ja podia fazer.
    if get_user_entity_permissions(
        session, current_user["id"], str(current_user.get("login_email") or ""), entity_id
    ).get("can_manage_tenant_structure"):
        return ""
    return DEFAULT_MENU_MESSAGE_V1 if int(row_entity_id) == int(owner_id) else OTHER_ENTITY_MENU_MESSAGE_V1


def protect_default_menu_v1(settings_tab: str, *, fields: bool = False, menu_key: str = ""):
    """Decorador (o primeiro a seguir a rota): recusa antes de gravar, simular ou limpar dados."""

    def decorate(handler):
        @functools.wraps(handler)
        def wrapper(*args, **kwargs):
            request = kwargs["request"]
            key = menu_key or resolve_menu_key_alias(kwargs.get("menu_key"))
            handler_globals = inspect.unwrap(handler).__globals__
            with handler_globals.get("SessionLocal", SessionLocal)() as session:
                error = _menu_write_error_v1(session, request, handler_globals, key, fields=fields)
            if not error:
                return handler(*args, **kwargs)
            if request.headers.get("x-requested-with") == "appgenesis-ajax-save":
                return JSONResponse({"ok": False, "error": error}, status_code=403)
            if b"purge_preview=1" in (request.scope.get("query_string") or b""):
                return JSONResponse({"affected_people": 0, "affected_records": 0, "preview_failed": True})
            in_list = "subprocess_return_url" in kwargs
            return RedirectResponse(
                url=_build_settings_redirect_url(
                    error_message=error,
                    redirect_menu="sessoes" if in_list else kwargs.get("redirect_menu", "administrativo"),
                    redirect_target="#menu-subprocess-card-active"
                    if in_list
                    else kwargs.get("redirect_target", "#settings-menu-edit-card"),
                    settings_edit_key=key if settings_tab else "",
                    settings_action="edit" if settings_tab else "",
                    settings_tab=settings_tab,
                    return_url=kwargs.get("subprocess_return_url") or kwargs.get("return_url", ""),
                ),
                status_code=HTTP_303_SEE_OTHER,
            )

        return wrapper

    return decorate


# ###################################################################################
# LIMPEZA DE DADOS OCULTOS AO GRAVAR A CONFIGURACAO (com simulacao para confirmar antes)
# ###################################################################################

import logging
from contextvars import ContextVar

from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal, engine
from appgenesis.services.process_settings.hidden_data_purge import purge_hidden_process_data

_logger = logging.getLogger(__name__)
_PREVIEW_CONNECTION_V1: ContextVar = ContextVar("settings_purge_preview_connection_v1", default=None)


def open_settings_session_v1(session_factory=SessionLocal) -> Session:
    """Sessao dos handlers de configuracao. Em simulacao, tudo corre numa transacao que e desfeita."""
    connection = _PREVIEW_CONNECTION_V1.get()
    if connection is not None:
        return Session(bind=connection, join_transaction_mode="create_savepoint", autoflush=False)
    return session_factory()


def _purge_preview_response_v1(handler, args, kwargs, request: Request, menu_key: str) -> JSONResponse:
    # Mesmas dependencias que o handler (os testes trocam-nas no modulo do handler).
    handler_globals = inspect.unwrap(handler).__globals__
    session_factory = handler_globals.get("SessionLocal", SessionLocal)
    with session_factory() as auth_session:
        user = handler_globals.get("get_current_user", get_current_user)(request, auth_session)
        allowed = user is not None and handler_globals.get("can_act_on_menu_v1", can_act_on_menu_v1)(
            auth_session,
            user_id=user["id"],
            entity_id=handler_globals.get("get_session_entity_id", get_session_entity_id)(request),
            menu_key=MENU_SESSOES_KEY_V1,
            action="editar",
        )
    if not allowed:
        return JSONResponse({"affected_people": 0, "affected_records": 0}, status_code=403)

    bind = session_factory.kw.get("bind") if hasattr(session_factory, "kw") else None
    connection = (bind or engine).connect()
    transaction = connection.begin()
    token = _PREVIEW_CONNECTION_V1.set(connection)
    try:
        handler(*args, **kwargs)
        with Session(bind=connection, join_transaction_mode="create_savepoint", autoflush=False) as session:
            plan = purge_hidden_process_data(session, menu_key, apply=False)
    except Exception:  # sem simulacao a gravacao segue sem confirmacao; a limpeza corre na mesma
        _logger.exception("Falha ao simular a limpeza de dados ocultos do menu %s", menu_key)
        return JSONResponse({"affected_people": 0, "affected_records": 0, "preview_failed": True})
    finally:
        _PREVIEW_CONNECTION_V1.reset(token)
        transaction.rollback()
        connection.close()
    return JSONResponse({"affected_people": plan.affected_people, "affected_records": plan.affected_records})


def purge_hidden_data_after_save_v1(handler):
    """Depois de gravar a configuracao de um processo, apaga os dados que deixaram de ser visiveis.
    Com ?purge_preview=1 so simula (nada fica gravado) e devolve quantas fichas/registos perdem dados."""

    @functools.wraps(handler)
    def wrapper(*args, **kwargs):
        request = kwargs.get("request")
        menu_key = str(kwargs.get("menu_key") or "")
        if isinstance(request, Request) and b"purge_preview=1" in (request.scope.get("query_string") or b""):
            return _purge_preview_response_v1(handler, args, kwargs, request, menu_key)

        response = handler(*args, **kwargs)
        try:
            # Mesma fabrica de sessoes que o handler (os testes trocam-na no modulo do handler).
            with inspect.unwrap(handler).__globals__.get("SessionLocal", SessionLocal)() as session:
                plan = purge_hidden_process_data(session, menu_key, apply=True)
                if not plan.is_empty():
                    session.commit()
        except Exception:  # a configuracao ja foi gravada; a limpeza volta a correr na proxima gravacao
            _logger.exception("Falha ao limpar dados ocultos do menu %s", menu_key)
        return response

    return wrapper
