"""Transportes de configuracao (estilo request SAP).

Cada gravacao de configuracao cai na request atual do utilizador (STGK000001 no staging,
PRDK000001 em producao). O objeto transportado e o menu inteiro (ou o bloco de dados da
entidade): fica preso a uma unica request aberta ate ser liberada.

Sem APP_ENVIRONMENT valido o mecanismo fica desligado e as gravacoes seguem livres (dev/CI).
Regra completa: docs/specs/transportes-configuracao.md.
"""

from __future__ import annotations

import asyncio
import functools
import inspect as inspect_module
import json
import logging
from uuid import uuid4
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import and_, delete, insert, inspect, select, text, update
from sqlalchemy.orm import Session

from appgenesis.config.settings import app_environment
from appgenesis.db.session import SessionLocal
from appgenesis.models.base import Base
from appgenesis.models.entity import Entity
from appgenesis.models.support import SupportTicketCounter
from appgenesis.models.transport import TransportCurrentRequest, TransportRequest, TransportRequestObject

_logger = logging.getLogger(__name__)

TRANSPORT_PREFIXES_V1 = {"staging": "STGK", "production": "PRDK"}
TRANSPORT_ENVIRONMENT_LABELS_V1 = {"staging": "Staging", "production": "Produção"}
TRANSPORT_STATUS_OPEN = "aberta"
TRANSPORT_STATUS_RELEASED = "liberada"
TRANSPORT_TAB_URL_V1 = "/users/new?menu=administrativo&admin_tab=transportes#transportes-card"

MSG_NO_REQUEST_V1 = "Escolha ou crie uma request em Administrativo > Transportes antes de gravar configuração."

# Tabelas de configuracao vigiadas: tabela -> (tipo de objeto, colunas da chave primaria).
CONFIG_TABLES_V1: dict[str, tuple[str, tuple[str, ...]]] = {
    "sidebar_menu_settings": ("menu", ("id",)),
    "entity_menu_data": ("menu_data", ("entity_id", "menu_key", "data_key")),
    "departments": ("departments", ("id",)),
    "roles": ("roles", ("id",)),
}
# Dados de autorizacao (utilizadores e perfis de cada ambiente): nao viajam nem precisam de request.
UNTRACKED_MENU_DATA_KEYS_V1 = frozenset({"authorization_functions", "authorization_profile_fields"})


def is_adam_local_menu_data_v1(menu_key: Any) -> bool:
    """Configuração, planos e auditoria Adam pertencem exclusivamente ao ambiente atual."""
    return str(menu_key or "").strip().lower() == "adam"


def is_untracked_menu_data_v1(menu_key: Any, data_key: Any) -> bool:
    return is_adam_local_menu_data_v1(menu_key) or str(data_key or '') in UNTRACKED_MENU_DATA_KEYS_V1


def is_entity_local_menu_v1(session: Session, menu_key: Any, entity_id: int | None) -> bool:
    """True only when this entity owns the effective menu row, not a shared owner default."""
    clean_key = str(menu_key or "").strip().lower()
    if not clean_key or entity_id is None:
        return False

    owner_entity_id = session.execute(
        select(Entity.id)
        .where(Entity.profile_scope == "owner", Entity.is_active.is_(True))
        .order_by(Entity.id)
        .limit(1)
    ).scalar_one_or_none()
    if owner_entity_id is None:
        return False

    rows = session.execute(
        text(
            "SELECT entity_id, menu_config FROM sidebar_menu_settings "
            "WHERE lower(trim(menu_key)) = :menu_key"
        ),
        {"menu_key": clean_key},
    ).all()
    by_entity = {int(row.entity_id): row for row in rows if row.entity_id is not None}
    active_id = int(entity_id)
    if active_id not in by_entity:
        return False

    owner_row = by_entity.get(int(owner_entity_id))
    if owner_row is not None:
        try:
            owner_config = json.loads(owner_row.menu_config or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            owner_config = {}
        if not isinstance(owner_config, dict):
            owner_config = {}
        from appgenesis.services.process_settings.normalizers import (
            MENU_VISIBILITY_SCOPE_ALL,
            get_menu_visibility_scope_mode,
        )

        if get_menu_visibility_scope_mode(owner_config) == MENU_VISIBILITY_SCOPE_ALL:
            return False

    return True
# Colunas de carimbo: mudam sozinhas em qualquer upsert e nao contam como alteracao.
_IGNORED_COLUMNS_V1 = {"created_at", "updated_at"}


class TransportError(ValueError):
    """Erro de regra dos transportes (mensagem pronta para o utilizador)."""


def transport_enabled() -> bool:
    return app_environment() is not None


def transport_prefix() -> str:
    return TRANSPORT_PREFIXES_V1.get(app_environment() or "", "")


def format_request_code(environment: str, number: int) -> str:
    return f"{TRANSPORT_PREFIXES_V1[environment]}{int(number):06d}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _entity_number(session: Session, entity_id: int | None) -> int | None:
    if entity_id is None:
        return None
    return session.execute(select(Entity.entity_number).where(Entity.id == entity_id)).scalar_one_or_none()


def _next_number(session: Session, environment: str) -> int:
    # Mesmo contador das solicitacoes de suporte (linha propria por ambiente): nunca reutiliza numeros.
    key = f"transport_{environment}"
    counter = session.execute(
        select(SupportTicketCounter).where(SupportTicketCounter.key == key).with_for_update()
    ).scalar_one_or_none()
    if counter is None:
        counter = SupportTicketCounter(key=key, last_value=0)
        session.add(counter)
    counter.last_value = int(counter.last_value or 0) + 1
    session.flush()
    return int(counter.last_value)


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


def can_use_transports_v1(session: Session, user: dict[str, Any] | None, entity_id: int | None) -> bool:
    """So quem pode editar Definicoes gere requests. Ver o Administrativo nao chega."""
    from appgenesis.services.access_filter import MENU_SESSOES_KEY_V1, can_act_on_menu_v1

    if user is None or entity_id is None:
        return False
    return can_act_on_menu_v1(
        session, user_id=user["id"], entity_id=entity_id, menu_key=MENU_SESSOES_KEY_V1, action="editar"
    )


def create_request(session: Session, *, entity_id: int, user: dict[str, Any], description: str) -> TransportRequest:
    environment = app_environment()
    if environment is None:
        raise TransportError("Transportes desligados: APP_ENVIRONMENT não está definido neste servidor.")
    clean_description = " ".join(str(description or "").split())[:200]
    if not clean_description:
        raise TransportError("Indique a descrição da request.")
    number = _next_number(session, environment)
    transport = TransportRequest(
        code=format_request_code(environment, number),
        environment=environment,
        number=number,
        description=clean_description,
        status=TRANSPORT_STATUS_OPEN,
        entity_id=entity_id,
        entity_number=_entity_number(session, entity_id),
        created_by_user_id=int(user["id"]),
        created_by_name=str(user.get("full_name") or user.get("login_email") or "")[:150],
    )
    session.add(transport)
    session.flush()
    set_current_request(session, user_id=int(user["id"]), request_id=transport.id, entity_id=entity_id)
    return transport


def list_requests(session: Session, *, entity_id: int | None) -> list[TransportRequest]:
    environment = app_environment()
    if environment is None or entity_id is None:
        return []
    return list(
        session.execute(
            select(TransportRequest)
            .where(TransportRequest.environment == environment, TransportRequest.entity_id == entity_id)
            .order_by(TransportRequest.number.desc())
        ).scalars()
    )


def request_objects(session: Session, request_id: int) -> list[TransportRequestObject]:
    return list(
        session.execute(
            select(TransportRequestObject)
            .where(TransportRequestObject.request_id == request_id)
            .order_by(TransportRequestObject.object_type, TransportRequestObject.object_key)
        ).scalars()
    )


def _own_request(session: Session, *, request_id: int, user_id: int, entity_id: int | None) -> TransportRequest:
    transport = session.get(TransportRequest, int(request_id))
    if (
        transport is None
        or transport.environment != app_environment()
        or transport.entity_id != entity_id
    ):
        raise TransportError("Request não encontrada nesta entidade.")
    if transport.created_by_user_id != int(user_id):
        raise TransportError(f"A request {transport.code} pertence a {transport.created_by_name}.")
    return transport


def set_current_request(session: Session, *, user_id: int, request_id: int, entity_id: int | None) -> TransportRequest:
    transport = _own_request(session, request_id=request_id, user_id=user_id, entity_id=entity_id)
    if transport.status != TRANSPORT_STATUS_OPEN:
        raise TransportError(f"A request {transport.code} já foi liberada.")
    current = session.get(TransportCurrentRequest, int(user_id))
    if current is None:
        session.add(TransportCurrentRequest(user_id=int(user_id), request_id=transport.id))
    else:
        current.request_id = transport.id
    session.flush()
    return transport


def get_current_request(session: Session, *, user_id: int, entity_id: int | None) -> TransportRequest | None:
    current = session.get(TransportCurrentRequest, int(user_id))
    if current is None:
        return None
    transport = session.get(TransportRequest, current.request_id)
    if (
        transport is None
        or transport.status != TRANSPORT_STATUS_OPEN
        or transport.environment != app_environment()
        or transport.entity_id != entity_id
    ):
        return None
    return transport


def delete_request(session: Session, *, request_id: int, user_id: int, entity_id: int | None) -> str:
    transport = _own_request(session, request_id=request_id, user_id=user_id, entity_id=entity_id)
    if transport.status != TRANSPORT_STATUS_OPEN:
        raise TransportError(f"A request {transport.code} já foi liberada e não pode ser eliminada.")
    code = transport.code
    session.execute(delete(TransportCurrentRequest).where(TransportCurrentRequest.request_id == transport.id))
    session.execute(delete(TransportRequestObject).where(TransportRequestObject.request_id == transport.id))
    session.delete(transport)
    session.flush()
    return code


def remove_request_object(
    session: Session, *, request_id: int, object_id: int, user_id: int, entity_id: int | None
) -> TransportRequestObject:
    transport = _own_request(session, request_id=request_id, user_id=user_id, entity_id=entity_id)
    if transport.status != TRANSPORT_STATUS_OPEN:
        raise TransportError(f"A request {transport.code} já foi liberada.")
    item = session.get(TransportRequestObject, int(object_id))
    if item is None or item.request_id != transport.id:
        raise TransportError("Objeto não encontrado nesta request.")
    session.delete(item)
    session.flush()
    return item


def release_request(
    session: Session, *, request_id: int, user: dict[str, Any], entity_id: int | None, can_release: bool,
    destination_environment: str | None = None,
) -> TransportRequest:
    if not can_release:
        raise TransportError("Só o administrador da entidade pode liberar requests.")
    transport = _own_request(session, request_id=request_id, user_id=int(user["id"]), entity_id=entity_id)
    if transport.status != TRANSPORT_STATUS_OPEN:
        raise TransportError(f"A request {transport.code} já foi liberada.")
    current_environment = app_environment()
    if destination_environment is None and current_environment:
        destination_environment = "production" if current_environment == "staging" else "staging"
    if destination_environment not in {"staging", "production"} or destination_environment == current_environment:
        raise TransportError("Escolha o outro ambiente como destino da request.")
    items = request_objects(session, transport.id)
    if not items:
        raise TransportError(f"A request {transport.code} não tem objetos.")
    for item in items:
        # Versao final do objeto no momento da liberacao (o que viaja para o outro ambiente).
        item.payload = json.dumps(read_object_payload(session, item), ensure_ascii=False, default=str)
    transport.status = TRANSPORT_STATUS_RELEASED
    transport.released_at = _now()
    transport.released_by_user_id = int(user["id"])
    transport.released_by_name = str(user.get("full_name") or user.get("login_email") or "")[:150]
    transport.destination_environment = destination_environment
    transport.delivery_id = str(uuid4())
    transport.delivery_status = "a_enviar"
    transport.delivery_error = None
    session.execute(delete(TransportCurrentRequest).where(TransportCurrentRequest.request_id == transport.id))
    session.flush()
    return transport


OBJECT_TYPE_LABELS_V1 = {
    "menu": "Menu",
    "menu_data": "Dados da entidade",
    "departments": "Departamentos",
    "roles": "Cargos",
}


def build_transport_state(
    session: Session, *, user: dict[str, Any] | None, entity_id: int | None, can_edit: bool, can_release: bool
) -> dict[str, Any]:
    """Dados do separador Transportes e do resumo de requests no Home."""
    environment = app_environment()
    if environment is None or user is None or not can_edit:
        return {"enabled": False}
    user_id = int(user["id"])
    current = get_current_request(session, user_id=user_id, entity_id=entity_id)
    rows = []
    for transport in list_requests(session, entity_id=entity_id):
        rows.append(
            {
                "id": transport.id,
                "code": transport.code,
                "description": transport.description,
                "status": transport.status,
                "is_open": transport.status == TRANSPORT_STATUS_OPEN,
                "is_mine": transport.created_by_user_id == user_id,
                "is_current": current is not None and current.id == transport.id,
                "created_by_name": transport.created_by_name,
                "created_at": transport.created_at.strftime("%d/%m/%Y %H:%M") if transport.created_at else "",
                "released_at": transport.released_at.strftime("%d/%m/%Y %H:%M") if transport.released_at else "",
                "released_by_name": transport.released_by_name or "",
                "destination_environment": transport.destination_environment or "",
                "delivery_status": transport.delivery_status or "",
                "delivery_error": transport.delivery_error or "",
                "objects": [
                    {
                        "id": item.id,
                        "type_label": OBJECT_TYPE_LABELS_V1.get(item.object_type, item.object_type),
                        "key": item.object_key,
                        "label": item.label,
                        "owner_entity_number": item.owner_entity_number,
                        "change_count": item.change_count,
                        "last_changed_at": item.last_changed_at.strftime("%d/%m/%Y %H:%M") if item.last_changed_at else "",
                    }
                    for item in request_objects(session, transport.id)
                ],
            }
        )
    return {
        "enabled": True,
        "environment": environment,
        "environment_label": TRANSPORT_ENVIRONMENT_LABELS_V1[environment],
        "prefix": TRANSPORT_PREFIXES_V1[environment],
        "current": None if current is None else {"id": current.id, "code": current.code, "description": current.description},
        "open_requests": [row for row in rows if row["is_open"]],
        "released_requests": [row for row in rows if not row["is_open"]],
        "my_open_requests": [row for row in rows if row["is_open"] and row["is_mine"]],
        "can_release": bool(can_release),
    }


# ---------------------------------------------------------------------------
# Objetos: fotografia das tabelas de configuracao
# ---------------------------------------------------------------------------

Snapshot = dict[str, dict[tuple, dict[str, Any]]]


@dataclass(frozen=True)
class ObjectRef:
    object_type: str
    object_key: str
    owner_entity_number: int
    label: str


def take_config_snapshot(session: Session) -> Snapshot:
    # shortcut: le as tabelas de configuracao inteiras (dezenas de linhas); filtrar por menu se crescerem muito.
    # Conexao da propria sessao: um inspector sobre o engine pode devolver a mesma conexao ao pool (rollback).
    existing = set(inspect(session.connection()).get_table_names())
    snapshot: Snapshot = {}
    for table_name, (_object_type, pk_columns) in CONFIG_TABLES_V1.items():
        table = Base.metadata.tables.get(table_name)
        if table is None or table_name not in existing:
            continue
        rows: dict[tuple, dict[str, Any]] = {}
        for row in session.execute(select(table)).mappings():
            if table_name == "entity_menu_data" and is_untracked_menu_data_v1(row["menu_key"],row["data_key"]):
                continue
            rows[tuple(row[column] for column in pk_columns)] = dict(row)
        snapshot[table_name] = rows
    return snapshot


def _comparable(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    result = {key: value for key, value in row.items() if key not in _IGNORED_COLUMNS_V1}
    raw_config = result.get("menu_config")
    if isinstance(raw_config, str):
        try:
            config = json.loads(raw_config)
        except ValueError:
            return result
        if isinstance(config, dict):
            # *_refresh_version sao carimbos de cache (ex.: o menu administrativo muda em cada gravacao).
            result["menu_config"] = {k: v for k, v in config.items() if not str(k).endswith("_refresh_version")}
    return result


def diff_snapshots(before: Snapshot, after: Snapshot) -> dict[str, dict[tuple, tuple[dict | None, dict | None]]]:
    changes: dict[str, dict[tuple, tuple[dict | None, dict | None]]] = {}
    for table_name in set(before) | set(after):
        old_rows = before.get(table_name, {})
        new_rows = after.get(table_name, {})
        table_changes = {
            pk: (old_rows.get(pk), new_rows.get(pk))
            for pk in set(old_rows) | set(new_rows)
            if _comparable(old_rows.get(pk)) != _comparable(new_rows.get(pk))
        }
        if table_changes:
            changes[table_name] = table_changes
    return changes


def objects_from_changes(session: Session, changes: dict) -> list[ObjectRef]:
    numbers = dict(session.execute(select(Entity.id, Entity.entity_number)).all())
    refs: dict[tuple, ObjectRef] = {}
    for table_name, table_changes in changes.items():
        object_type = CONFIG_TABLES_V1[table_name][0]
        for old_row, new_row in table_changes.values():
            row = new_row or old_row or {}
            entity_number = int(numbers.get(row.get("entity_id")) or 0)
            if object_type == "menu":
                key = str(row.get("menu_key") or "").strip().lower()
                label = str(row.get("menu_label") or key)
            elif object_type == "menu_data":
                key = f"{str(row.get('menu_key') or '').strip().lower()}/{row.get('data_key') or ''}"
                label = key
            elif object_type == "departments":
                key, label = "departments", "Departamentos"
            else:
                key, label = "roles", "Cargos"
            refs[(object_type, key, entity_number)] = ObjectRef(object_type, key, entity_number, label[:200])
    return list(refs.values())


def find_locked_objects(session: Session, refs: list[ObjectRef], request_id: int) -> list[tuple[ObjectRef, TransportRequest]]:
    locked = []
    for ref in refs:
        other = session.execute(
            select(TransportRequest)
            .join(TransportRequestObject, TransportRequestObject.request_id == TransportRequest.id)
            .where(
                TransportRequest.status == TRANSPORT_STATUS_OPEN,
                TransportRequest.id != request_id,
                TransportRequestObject.object_type == ref.object_type,
                TransportRequestObject.object_key == ref.object_key,
                TransportRequestObject.owner_entity_number == ref.owner_entity_number,
            )
            .limit(1)
        ).scalar_one_or_none()
        if other is not None:
            locked.append((ref, other))
    return locked


def register_objects(session: Session, transport: TransportRequest, refs: list[ObjectRef], user_id: int) -> None:
    for ref in refs:
        item = session.execute(
            select(TransportRequestObject).where(
                TransportRequestObject.request_id == transport.id,
                TransportRequestObject.object_type == ref.object_type,
                TransportRequestObject.object_key == ref.object_key,
                TransportRequestObject.owner_entity_number == ref.owner_entity_number,
            )
        ).scalar_one_or_none()
        if item is None:
            session.add(
                TransportRequestObject(
                    request_id=transport.id,
                    object_type=ref.object_type,
                    object_key=ref.object_key,
                    owner_entity_number=ref.owner_entity_number,
                    label=ref.label,
                    last_changed_by_user_id=user_id,
                )
            )
        else:
            item.change_count = int(item.change_count or 0) + 1
            item.last_changed_at = _now()
            item.last_changed_by_user_id = user_id
            item.label = ref.label
    session.flush()


def revert_changes(session: Session, changes: dict) -> None:
    """Repoe as linhas como estavam antes da gravacao (objeto bloqueado noutra request)."""
    for table_name, table_changes in changes.items():
        table = Base.metadata.tables[table_name]
        pk_columns = CONFIG_TABLES_V1[table_name][1]
        for pk, (old_row, new_row) in table_changes.items():
            where = and_(*(table.c[column] == value for column, value in zip(pk_columns, pk)))
            if old_row is None:
                session.execute(delete(table).where(where))
            elif new_row is None:
                session.execute(insert(table).values(**old_row))
            else:
                session.execute(update(table).where(where).values(**old_row))
    session.flush()


def read_object_payload(session: Session, item: TransportRequestObject) -> dict[str, Any]:
    entity_id = session.execute(
        select(Entity.id).where(Entity.entity_number == item.owner_entity_number)
    ).scalar_one_or_none()
    snapshot = take_config_snapshot(session)
    rows: list[dict[str, Any]] = []
    for table_name, (object_type, _pk) in CONFIG_TABLES_V1.items():
        if object_type != item.object_type:
            continue
        for row in snapshot.get(table_name, {}).values():
            if row.get("entity_id") != entity_id:
                continue
            if object_type == "menu" and str(row.get("menu_key") or "").strip().lower() != item.object_key:
                continue
            if object_type == "menu_data" and (
                f"{str(row.get('menu_key') or '').strip().lower()}/{row.get('data_key') or ''}" != item.object_key
            ):
                continue
            rows.append({key: value for key, value in row.items() if key not in {"id", "entity_id"}})
    return {
        "object_type": item.object_type,
        "object_key": item.object_key,
        "owner_entity_number": item.owner_entity_number,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Gravacoes de configuracao: decorador das rotas
# ---------------------------------------------------------------------------


def _find_request(args: tuple, kwargs: dict) -> Request | None:
    candidate = kwargs.get("request")
    if isinstance(candidate, Request):
        return candidate
    return next((arg for arg in args if isinstance(arg, Request)), None)


def _blocked_response(request: Request, message: str):
    if request.headers.get("x-requested-with") == "appgenesis-ajax-save":
        return JSONResponse({"ok": False, "error": message}, status_code=status.HTTP_409_CONFLICT)
    referer = urlsplit(request.headers.get("referer") or "")
    # So o caminho local: nunca redirecionar para outro dominio.
    if referer.path.startswith("/") and not referer.path.startswith("//"):
        query = [(key, value) for key, value in parse_qsl(referer.query) if key not in {"error", "success"}]
        query.append(("error", message))
        url = urlunsplit(("", "", referer.path, urlencode(query), referer.fragment))
    else:
        url = "/users/new?" + urlencode(
            {"menu": "administrativo", "admin_tab": "transportes", "error": message}
        ) + "#transportes-card"
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)


def _lock_message(locked: list[tuple[ObjectRef, TransportRequest]]) -> str:
    ref, other = locked[0]
    return (
        f"Gravação desfeita: o objeto \"{ref.label}\" está na request {other.code} "
        f"({other.created_by_name}), ainda aberta."
    )


def _before_save(
    handler: Callable,
    request: Request | None,
    kwargs: dict[str, Any],
    local_entity_menu_param: str | None,
):
    """Devolve (resposta de bloqueio, contexto). Contexto None = nao vigiar esta gravacao."""
    if request is None or not transport_enabled():
        return None, None
    from appgenesis.routes.profile.process_settings.common import _PREVIEW_CONNECTION_V1
    from appgenesis.services.session import get_current_user, get_session_entity_id

    if _PREVIEW_CONNECTION_V1.get() is not None:  # simulacao de limpeza: nada fica gravado
        return None, None
    handler_globals = getattr(inspect_module.unwrap(handler), "__globals__", {})
    session_factory = handler_globals.get("SessionLocal", SessionLocal)
    with session_factory() as session:
        user = handler_globals.get("get_current_user", get_current_user)(request, session)
        if user is None:
            return None, None  # o handler trata o login
        entity_id = get_session_entity_id(request)
        if local_entity_menu_param and is_entity_local_menu_v1(
            session, kwargs.get(local_entity_menu_param), entity_id
        ):
            return None, None
        transport = get_current_request(session, user_id=int(user["id"]), entity_id=entity_id)
        if transport is None:
            return _blocked_response(request, MSG_NO_REQUEST_V1), None
        before = take_config_snapshot(session)
    return None, (session_factory, int(user["id"]), transport.id, before)


def _after_save(request: Request, context: tuple, response: Any):
    session_factory, user_id, request_id, before = context
    try:
        with session_factory() as session:
            changes = diff_snapshots(before, take_config_snapshot(session))
            if not changes:
                return response
            refs = objects_from_changes(session, changes)
            locked = find_locked_objects(session, refs, request_id)
            if locked:
                revert_changes(session, changes)
                session.commit()
                return _blocked_response(request, _lock_message(locked))
            transport = session.get(TransportRequest, request_id)
            register_objects(session, transport, refs, user_id)
            session.commit()
    except Exception:  # a configuracao ja foi gravada; registar a falha sem perder a gravacao
        _logger.exception("Falha ao registar a gravacao na request de transporte %s", request_id)
    return response


def track_config_transport_v1(
    handler: Callable | None = None, *, local_entity_menu_param: str | None = None
) -> Callable:
    """Liga uma rota de configuracao a request, com excecao opcional para menu da entidade ativa.

    O bypass local so se aplica quando a entidade ativa possui a linha efetiva do menu.
    Menus Default partilhados do owner continuam sujeitos a transporte.
    """
    if handler is None:
        return lambda wrapped: track_config_transport_v1(
            wrapped, local_entity_menu_param=local_entity_menu_param
        )
    if asyncio.iscoroutinefunction(handler):

        @functools.wraps(handler)
        async def async_wrapper(*args, **kwargs):
            request = _find_request(args, kwargs)
            blocked, context = _before_save(handler, request, kwargs, local_entity_menu_param)
            if blocked is not None:
                return blocked
            response = await handler(*args, **kwargs)
            return response if context is None else _after_save(request, context, response)

        async_wrapper.transport_tracked_v1 = True
        return async_wrapper

    @functools.wraps(handler)
    def wrapper(*args, **kwargs):
        request = _find_request(args, kwargs)
        blocked, context = _before_save(handler, request, kwargs, local_entity_menu_param)
        if blocked is not None:
            return blocked
        response = handler(*args, **kwargs)
        return response if context is None else _after_save(request, context, response)

    wrapper.transport_tracked_v1 = True
    return wrapper
