"""Transportes de configuracao (fase 2): ficheiro da request, importacao com diff e desfazer.

Fluxo: request liberada -> Descarregar (JSON + SHA-256) -> no outro ambiente Importar (pre-visualizacao
com diff e avisos) -> Aplicar (fotografia antes + limpeza de dados ocultos) -> Desfazer (repoe a fotografia).
Cada objeto vai para a entidade com o mesmo Nº. Objetos da entidade owner (menus partilhados) sao globais:
so o owner do sistema os importa. Regra: docs/specs/transportes-configuracao.md.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from appgenesis.config.settings import app_environment
from appgenesis.models.base import Base
from appgenesis.models.entity import Entity
from appgenesis.models.transport import TransportImport, TransportRequest
from appgenesis.services.transport_requests import (
    CONFIG_TABLES_V1,
    OBJECT_TYPE_LABELS_V1,
    TRANSPORT_STATUS_RELEASED,
    ObjectRef,
    TransportError,
    UNTRACKED_MENU_DATA_KEYS_V1,
    is_untracked_menu_data_v1,
    is_adam_local_menu_data_v1,
    _comparable,
    create_request,
    find_locked_objects,
    objects_from_changes,
    read_object_payload,
    register_objects,
    request_objects,
    revert_changes,
    take_config_snapshot,
)

TRANSPORT_FILE_FORMAT_V1 = "appgenesis-transport-v1"
MAX_TRANSPORT_FILE_BYTES_V1 = 5 * 1024 * 1024
IMPORT_PENDING = "pendente"
IMPORT_APPLIED = "aplicada"
IMPORT_UNDONE = "desfeita"
IMPORT_CANCELLED = "cancelada"
IMPORT_COMPARISON = "comparacao"
IMPORT_RECEIVED = "recebida"
STATE_KIND_V1 = "estado"
_TIMESTAMP_COLUMNS = {"created_at", "updated_at"}
_TABLE_BY_TYPE = {object_type: table for table, (object_type, _pk) in CONFIG_TABLES_V1.items()}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _canonical(body: dict[str, Any]) -> str:
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _sha256(body: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Ficheiro
# ---------------------------------------------------------------------------


def build_transport_file(session: Session, *, request_id: int, entity_id: int | None) -> tuple[str, str]:
    """(nome do ficheiro, conteudo JSON) de uma request liberada desta entidade e deste ambiente."""
    transport = session.get(TransportRequest, int(request_id))
    if transport is None or transport.entity_id != entity_id or transport.environment != app_environment():
        raise TransportError("Request não encontrada nesta entidade.")
    if transport.status != TRANSPORT_STATUS_RELEASED:
        raise TransportError(f"A request {transport.code} ainda não foi liberada.")
    body = {
        "format": TRANSPORT_FILE_FORMAT_V1,
        "code": transport.code,
        "environment": transport.environment,
        "description": transport.description,
        "entity_number": transport.entity_number,
        "created_by_name": transport.created_by_name,
        "released_at": transport.released_at.isoformat() if transport.released_at else "",
        "released_by_name": transport.released_by_name or "",
        "objects": [
            {
                "object_type": item.object_type,
                "object_key": item.object_key,
                "owner_entity_number": item.owner_entity_number,
                "label": item.label,
                "payload": json.loads(item.payload or "{}"),
            }
            for item in request_objects(session, transport.id)
        ],
    }
    content = json.dumps({**body, "sha256": _sha256(body)}, ensure_ascii=False, indent=2, default=str)
    return f"{transport.code}.json", content


def parse_transport_file(raw: bytes) -> dict[str, Any]:
    """Valida formato, checksum e ambiente. Devolve o corpo (sem sha256)."""
    if len(raw) > MAX_TRANSPORT_FILE_BYTES_V1:
        raise TransportError("Ficheiro demasiado grande (máximo 5 MB).")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise TransportError("Ficheiro inválido: não é um JSON de request de transporte.")
    if not isinstance(data, dict) or data.get("format") != TRANSPORT_FILE_FORMAT_V1:
        raise TransportError("Ficheiro inválido: formato de request desconhecido.")
    checksum = str(data.pop("sha256", "") or "")
    if not checksum or checksum != _sha256(data):
        raise TransportError("Ficheiro alterado ou corrompido: o SHA-256 não confere.")
    if not isinstance(data.get("objects"), list) or (not data["objects"] and data.get("kind") != STATE_KIND_V1):
        raise TransportError("A request não tem objetos.")
    if any(isinstance(item,dict) and item.get("object_type") == "menu_data" and
           (is_adam_local_menu_data_v1(str(item.get("object_key") or "").partition("/")[0])
            or any(isinstance(row,dict) and is_adam_local_menu_data_v1(row.get("menu_key"))
                    for row in ((item.get("payload") or {}).get("rows") or [])))
           for item in data["objects"]):
        raise TransportError("O ficheiro contém dados locais do Adam que não podem ser transportados.")

    if data.get("environment") == app_environment():
        raise TransportError(f"O ficheiro {data.get('code')} já é deste ambiente: carregue-o no outro.")
    return data


# ---------------------------------------------------------------------------
# Objetos no destino
# ---------------------------------------------------------------------------


def _entity_ids_by_number(session: Session) -> dict[int, int]:
    return {
        int(number): int(entity_id)
        for entity_id, number in session.execute(select(Entity.id, Entity.entity_number)).all()
        if number is not None
    }


def _owner_entity_numbers(session: Session) -> set[int]:
    return {
        int(number)
        for number in session.execute(
            select(Entity.entity_number).where(Entity.profile_scope == "owner")
        ).scalars()
        if number is not None
    }


def _row_matches(object_type: str, object_key: str, row: dict[str, Any]) -> bool:
    if object_type == "menu":
        return str(row.get("menu_key") or "").strip().lower() == object_key
    if object_type == "menu_data":
        return f"{str(row.get('menu_key') or '').strip().lower()}/{row.get('data_key') or ''}" == object_key
    return True  # departamentos/cargos: todas as linhas da entidade


def _current_rows(snapshot: dict, object_type: str, object_key: str, entity_id: int) -> dict[tuple, dict]:
    table = _TABLE_BY_TYPE[object_type]
    return {
        pk: row
        for pk, row in snapshot.get(table, {}).items()
        if row.get("entity_id") == entity_id and _row_matches(object_type, object_key, row)
    }


def _config_dict(raw: Any) -> dict[str, Any]:
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if not str(k).endswith("_refresh_version")}


def _describe_changes(object_type: str, current: list[dict], incoming: list[dict]) -> tuple[str, list[str]]:
    if not incoming:
        return "sem_conteudo", []
    if object_type == "menu":
        if not current:
            return "novo", []
        old, new = current[0], incoming[0]
        changes = sorted(
            column
            for column in new
            if column not in {"id", "entity_id", "menu_config"} | _TIMESTAMP_COLUMNS and old.get(column) != new.get(column)
        )
        old_config, new_config = _config_dict(old.get("menu_config")), _config_dict(new.get("menu_config"))
        changes += sorted(
            f"menu_config.{key}"
            for key in set(old_config) | set(new_config)
            if old_config.get(key) != new_config.get(key)
        )
        return ("alterado" if changes else "igual"), changes
    if object_type == "menu_data":
        if not current:
            return "novo", []
        return ("igual", []) if current[0].get("data") == incoming[0].get("data") else ("alterado", ["data"])
    # departamentos / cargos: por nome; os que so existem no destino ficam.
    by_name = {str(row.get("name") or ""): row for row in current}
    changes = []
    for row in incoming:
        name = str(row.get("name") or "")
        old = by_name.get(name)
        if old is None:
            changes.append(f"novo: {name}")
        elif any(old.get(k) != v for k, v in row.items() if k not in _TIMESTAMP_COLUMNS):
            changes.append(f"alterado: {name}")
    kept = sorted(set(by_name) - {str(row.get("name") or "") for row in incoming})
    changes += [f"só no destino (mantido): {name}" for name in kept]
    return ("alterado" if any(not c.startswith("só no destino") for c in changes) else "igual"), changes


def _apply_object(session: Session, object_type: str, object_key: str, entity_id: int, rows: list[dict]) -> None:
    if object_type == "menu_data" and any(
        is_untracked_menu_data_v1(row.get("menu_key"), row.get("data_key"))
        or f"{row.get('menu_key')}/{row.get('data_key')}" != object_key for row in rows
    ):
        raise TransportError("Objeto de dados não transportável ou chave inconsistente.")
    table = Base.metadata.tables[_TABLE_BY_TYPE[object_type]]
    columns = [c for c in table.c.keys() if c not in {"id", "entity_id"} | _TIMESTAMP_COLUMNS]
    if object_type in {"menu", "menu_data"}:
        row = rows[0]
        values = {c: row[c] for c in columns if c in row}
        if object_type == "menu":
            values["menu_key"] = object_key
            where = [table.c.entity_id == entity_id, table.c.menu_key == object_key]
        else:
            where = [
                table.c.entity_id == entity_id,
                table.c.menu_key == row.get("menu_key"),
                table.c.data_key == row.get("data_key"),
            ]
        exists = session.execute(select(table.c.entity_id).where(*where)).first() is not None
        if exists:
            session.execute(update(table).where(*where).values(**values))
        else:
            session.execute(insert(table).values(entity_id=entity_id, **values))
        return
    for row in rows:
        values = {c: row[c] for c in columns if c in row}
        where = [table.c.entity_id == entity_id, table.c.name == row.get("name")]
        if session.execute(select(table.c.id).where(*where)).first() is not None:
            session.execute(update(table).where(*where).values(**values))
        else:
            session.execute(insert(table).values(entity_id=entity_id, **values))


def _plan(
    session: Session, body: dict[str, Any], *, user_entity_number: int | None, is_owner_admin: bool, is_entity_admin: bool
) -> list[dict[str, Any]]:
    """Para cada objeto: estado no destino, alteracoes e se pode ser aplicado."""
    entity_ids = _entity_ids_by_number(session)
    owner_numbers = _owner_entity_numbers(session)
    snapshot = take_config_snapshot(session)
    items = []
    for raw in body["objects"]:
        object_type = str(raw.get("object_type") or "")
        object_key = str(raw.get("object_key") or "")
        number = int(raw.get("owner_entity_number") or 0)
        rows = list((raw.get("payload") or {}).get("rows") or [])
        item = {
            "object_type": object_type,
            "type_label": OBJECT_TYPE_LABELS_V1.get(object_type, object_type),
            "object_key": object_key,
            "label": str(raw.get("label") or object_key),
            "owner_entity_number": number,
            "rows": rows,
            "status": "",
            "changes": [],
            "blocked_reason": "",
        }
        entity_id = entity_ids.get(number)
        if object_type not in _TABLE_BY_TYPE:
            item["blocked_reason"] = "Tipo de objeto desconhecido."
        elif object_type == "menu_data" and object_key.rsplit("/", 1)[-1] in UNTRACKED_MENU_DATA_KEYS_V1:
            item["blocked_reason"] = "Autorizações são de cada ambiente: não se importam."
        elif object_type == "menu_data" and (
            is_untracked_menu_data_v1(*object_key.partition("/")[::2])
            or any(is_untracked_menu_data_v1(row.get("menu_key"),row.get("data_key"))
                   or f"{row.get('menu_key')}/{row.get('data_key')}" != object_key for row in rows)):
            item["blocked_reason"] = "Dados locais do ambiente ou chave de objeto inconsistente: não se importam."
            item["rows"] = []
            rows = []
        elif entity_id is None:
            item["blocked_reason"] = f"A entidade Nº {number} não existe neste ambiente."
        elif number in owner_numbers and not is_owner_admin:
            item["blocked_reason"] = "Objeto global (entidade owner): só o owner do sistema importa."
        elif not is_owner_admin and not (is_entity_admin and number == user_entity_number):
            item["blocked_reason"] = f"Sem permissão para importar na entidade Nº {number}."
        else:
            locked = find_locked_objects(session, [ObjectRef(object_type, object_key, number, item["label"])], -1)
            if locked:
                other = locked[0][1]
                item["blocked_reason"] = f"Está na request {other.code} ({other.created_by_name}), aberta neste ambiente."
        if entity_id is not None and object_type in _TABLE_BY_TYPE:
            current = list(_current_rows(snapshot, object_type, object_key, entity_id).values())
            item["status"], item["changes"] = _describe_changes(object_type, current, rows)
            if item["status"] == "sem_conteudo" and not item["blocked_reason"]:
                item["blocked_reason"] = "O ficheiro não traz conteúdo para este objeto."
        item["entity_id"] = entity_id
        item["can_apply"] = not item["blocked_reason"]
        items.append(item)
    return items


def _purge_counts(session: Session, items: list[dict[str, Any]], *, apply: bool) -> dict[str, int]:
    from appgenesis.services.process_settings.hidden_data_purge import purge_hidden_process_data

    totals = {"people": 0, "records": 0}
    for item in items:
        if item["can_apply"] and item["object_type"] == "menu" and item["status"] == "alterado":
            plan = purge_hidden_process_data(session, item["object_key"], apply=apply)
            totals["people"] += int(plan.affected_people or 0)
            totals["records"] += int(plan.affected_records or 0)
    return totals


# ---------------------------------------------------------------------------
# Importacao
# ---------------------------------------------------------------------------


def preview_import(
    session: Session,
    *,
    raw: bytes,
    entity_id: int,
    user: dict[str, Any],
    user_entity_number: int | None,
    is_owner_admin: bool,
    is_entity_admin: bool,
    existing_import_id: int | None = None,
) -> TransportImport:
    """Valida o ficheiro e calcula o diff (incluindo a limpeza de dados ocultos) sem gravar configuracao."""
    if not (is_owner_admin or is_entity_admin):
        raise TransportError("Só o administrador da entidade pode importar requests.")
    body = parse_transport_file(raw)
    is_state = body.get("kind") == STATE_KIND_V1
    items = _plan(
        session, body, user_entity_number=user_entity_number, is_owner_admin=is_owner_admin, is_entity_admin=is_entity_admin
    )
    only_here: list[dict[str, Any]] = []
    purge = {"people": 0, "records": 0}
    if is_state:
        # Comparacao (so leitura): o que existe aqui e nao veio no estado do outro ambiente.
        incoming = {(i["object_type"], i["object_key"], i["owner_entity_number"]) for i in items}
        only_here = [
            {"type_label": OBJECT_TYPE_LABELS_V1.get(ref.object_type, ref.object_type), "label": ref.label,
             "object_key": ref.object_key, "owner_entity_number": ref.owner_entity_number}
            for ref in all_object_refs(session)
            if (ref.object_type, ref.object_key, ref.owner_entity_number) not in incoming
        ]
    else:
        # Simulacao: aplica, conta o que a limpeza apagaria e desfaz tudo.
        savepoint = session.begin_nested()
        try:
            for item in items:
                if item["can_apply"] and item["status"] in {"novo", "alterado"}:
                    _apply_object(session, item["object_type"], item["object_key"], item["entity_id"], item["rows"])
            session.flush()
            purge = _purge_counts(session, items, apply=False)
        finally:
            savepoint.rollback()
    existing = session.get(TransportImport, int(existing_import_id)) if existing_import_id else None
    if existing is not None and (
        existing.entity_id != entity_id or existing.status != IMPORT_RECEIVED
        or existing.file_sha256 != _sha256(body)
    ):
        raise TransportError("A importação recebida já não está disponível para revisão.")
    previous = session.execute(
        select(TransportImport).where(
            TransportImport.request_code == body["code"], TransportImport.status == IMPORT_APPLIED
        )
    ).scalars().first()
    record = existing or TransportImport(
        request_code=str(body["code"])[:12],
        source_environment=str(body.get("environment") or "")[:20],
        description=str(body.get("description") or "")[:200],
        file_sha256=_sha256(body),
        content=_canonical(body),
        status=IMPORT_COMPARISON if is_state else IMPORT_PENDING,
        entity_id=entity_id,
        imported_by_user_id=int(user["id"]),
        imported_by_name=str(user.get("full_name") or user.get("login_email") or "")[:150],
    )
    record.status = IMPORT_COMPARISON if is_state else IMPORT_PENDING
    if existing is not None:
        record.imported_by_user_id = int(user["id"])
        record.imported_by_name = str(user.get("full_name") or user.get("login_email") or "")[:150]
    record.result = json.dumps(
        {
            "preview": [{k: v for k, v in item.items() if k not in {"rows", "entity_id"}} for item in items],
            "purge": purge,
            "only_here": only_here,
            "previous_import_at": previous.applied_at.strftime("%d/%m/%Y %H:%M") if previous and previous.applied_at else "",
        },
        ensure_ascii=False,
        default=str,
    )
    session.add(record)
    session.flush()
    return record


def _own_import(session: Session, import_id: int, entity_id: int | None) -> TransportImport:
    record = session.get(TransportImport, int(import_id))
    if record is None or record.entity_id != entity_id:
        raise TransportError("Importação não encontrada nesta entidade.")
    return record


def apply_import(
    session: Session,
    *,
    import_id: int,
    entity_id: int | None,
    user_entity_number: int | None,
    is_owner_admin: bool,
    is_entity_admin: bool,
) -> TransportImport:
    if not (is_owner_admin or is_entity_admin):
        raise TransportError("Só o administrador da entidade pode importar requests.")
    record = _own_import(session, import_id, entity_id)
    if record.status == IMPORT_COMPARISON:
        raise TransportError("Uma comparação não se aplica: crie uma request de alinhamento no outro ambiente.")
    if record.status != IMPORT_PENDING:
        raise TransportError(f"A importação de {record.request_code} já está {record.status}.")
    body = json.loads(record.content)
    # Recalcula no momento de aplicar: o destino pode ter mudado desde a pre-visualizacao.
    items = _plan(
        session, body, user_entity_number=user_entity_number, is_owner_admin=is_owner_admin, is_entity_admin=is_entity_admin
    )
    to_apply = [item for item in items if item["can_apply"] and item["status"] in {"novo", "alterado"}]
    before = take_config_snapshot(session)
    snapshot: dict[str, list] = {}
    for item in to_apply:
        table = _TABLE_BY_TYPE[item["object_type"]]
        rows = _current_rows(before, item["object_type"], item["object_key"], item["entity_id"])
        snapshot.setdefault(table, []).append(
            {
                "object_type": item["object_type"],
                "object_key": item["object_key"],
                "entity_id": item["entity_id"],
                "rows": [
                    {"pk": list(pk), "row": {k: v for k, v in row.items() if k not in _TIMESTAMP_COLUMNS}}
                    for pk, row in rows.items()
                ],
            }
        )
        _apply_object(session, item["object_type"], item["object_key"], item["entity_id"], item["rows"])
    session.flush()
    # Estado logo apos aplicar: Desfazer so repoe se ninguem mexeu depois.
    after = take_config_snapshot(session)
    for objects in snapshot.values():
        for obj in objects:
            obj["after"] = _object_rows_for_compare(after, obj)
    purge = _purge_counts(session, items, apply=True)
    record.snapshot = json.dumps(snapshot, ensure_ascii=False, default=str)
    record.result = json.dumps(
        {
            **json.loads(record.result or "{}"),
            "applied": [item["label"] for item in to_apply],
            "unchanged": [item["label"] for item in items if item["can_apply"] and item["status"] == "igual"],
            "skipped": [{"label": item["label"], "reason": item["blocked_reason"]} for item in items if not item["can_apply"]],
            "purge_applied": purge,
        },
        ensure_ascii=False,
        default=str,
    )
    record.status = IMPORT_APPLIED
    record.applied_at = _now()
    session.flush()
    return record


def _object_rows_for_compare(snapshot: dict, obj: dict) -> list:
    rows = _current_rows(snapshot, obj["object_type"], obj["object_key"], obj["entity_id"])
    return sorted(
        (json.dumps(_comparable({k: v for k, v in row.items() if k != "id"}), sort_keys=True, default=str) for row in rows.values())
    )


def undo_import(session: Session, *, import_id: int, entity_id: int | None, can_import: bool) -> TransportImport:
    """Repoe a configuracao dos objetos como estava antes de aplicar (dados apagados pela limpeza nao voltam)."""
    if not can_import:
        raise TransportError("Só o administrador da entidade pode desfazer importações.")
    record = _own_import(session, import_id, entity_id)
    if record.status != IMPORT_APPLIED:
        raise TransportError(f"A importação de {record.request_code} não está aplicada.")
    saved = json.loads(record.snapshot or "{}")
    current = take_config_snapshot(session)
    numbers = {entity_id_: number for number, entity_id_ in _entity_ids_by_number(session).items()}
    for objects in saved.values():
        for obj in objects:
            ref = ObjectRef(obj["object_type"], obj["object_key"], numbers.get(obj["entity_id"], 0), obj["object_key"])
            locked = find_locked_objects(session, [ref], -1)
            if locked:
                raise TransportError(
                    f"Não é possível desfazer: \"{obj['object_key']}\" está na request {locked[0][1].code}, aberta neste ambiente."
                )
            if "after" in obj and _object_rows_for_compare(current, obj) != obj["after"]:
                raise TransportError(
                    f"Não é possível desfazer: \"{obj['object_key']}\" foi alterado depois da importação."
                )
    changes: dict[str, dict] = {}
    for table, objects in saved.items():
        pk_columns = CONFIG_TABLES_V1[table][1]
        for obj in objects:
            before = {tuple(entry["pk"]): entry["row"] for entry in obj["rows"]}
            now = {
                pk: {k: v for k, v in row.items() if k not in _TIMESTAMP_COLUMNS}
                for pk, row in _current_rows(current, obj["object_type"], obj["object_key"], obj["entity_id"]).items()
            }
            table_changes = changes.setdefault(table, {})
            for pk in set(before) | set(now):
                if _comparable(before.get(pk)) != _comparable(now.get(pk)):
                    table_changes[tuple(pk)[: len(pk_columns)]] = (before.get(pk), now.get(pk))
    revert_changes(session, {table: rows for table, rows in changes.items() if rows})
    record.status = IMPORT_UNDONE
    record.undone_at = _now()
    session.flush()
    return record


def cancel_import(session: Session, *, import_id: int, entity_id: int | None) -> TransportImport:
    record = _own_import(session, import_id, entity_id)
    if record.status not in {IMPORT_PENDING, IMPORT_COMPARISON, IMPORT_RECEIVED}:
        raise TransportError(f"A importação de {record.request_code} já está {record.status}.")
    record.status = IMPORT_CANCELLED
    session.flush()
    return record


def list_imports(session: Session, *, entity_id: int | None) -> list[dict[str, Any]]:
    if entity_id is None:
        return []
    rows = []
    for record in session.execute(
        select(TransportImport).where(TransportImport.entity_id == entity_id).order_by(TransportImport.id.desc())
    ).scalars():
        result = json.loads(record.result or "{}")
        rows.append(
            {
                "id": record.id,
                "request_code": record.request_code,
                "description": record.description,
                "source_environment": record.source_environment,
                "status": record.status,
                "imported_by_name": record.imported_by_name,
                "created_at": record.created_at.strftime("%d/%m/%Y %H:%M") if record.created_at else "",
                "applied_at": record.applied_at.strftime("%d/%m/%Y %H:%M") if record.applied_at else "",
                "undone_at": record.undone_at.strftime("%d/%m/%Y %H:%M") if record.undone_at else "",
                "preview": result.get("preview") or [],
                "purge": result.get("purge") or {},
                "previous_import_at": result.get("previous_import_at") or "",
                "applied": result.get("applied") or [],
                "skipped": result.get("skipped") or [],
                "only_here": result.get("only_here") or [],
                "differences": sum(1 for item in result.get("preview") or [] if item.get("status") != "igual"),
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Fase 3: estado completo, comparacao entre ambientes e request de alinhamento
# ---------------------------------------------------------------------------


def all_object_refs(session: Session) -> list[ObjectRef]:
    """Todos os objetos transportaveis deste ambiente (menus, dados da entidade, departamentos, cargos)."""
    snapshot = take_config_snapshot(session)
    as_changes = {table: {pk: (None, row) for pk, row in rows.items()} for table, rows in snapshot.items() if rows}
    return sorted(
        objects_from_changes(session, as_changes),
        key=lambda ref: (ref.owner_entity_number, ref.object_type, ref.object_key),
    )


def build_state_file(session: Session) -> tuple[str, str]:
    """(nome, JSON) com o estado completo da configuracao deste ambiente, para comparar no outro."""
    environment = app_environment()
    if environment is None:
        raise TransportError("Transportes desligados: APP_ENVIRONMENT não está definido neste servidor.")
    # shortcut: read_object_payload fotografa as tabelas por objeto (dezenas de objetos); ler uma vez se crescer.
    body = {
        "format": TRANSPORT_FILE_FORMAT_V1,
        "kind": STATE_KIND_V1,
        "code": "ESTADO-" + {"staging": "STG", "production": "PRD"}[environment],
        "environment": environment,
        "description": f"Estado da configuração ({environment}) em {_now().strftime('%d/%m/%Y %H:%M')}",
        "objects": [
            {
                "object_type": ref.object_type,
                "object_key": ref.object_key,
                "owner_entity_number": ref.owner_entity_number,
                "label": ref.label,
                "payload": read_object_payload(session, ref),
            }
            for ref in all_object_refs(session)
        ],
    }
    content = json.dumps({**body, "sha256": _sha256(body)}, ensure_ascii=False, indent=2, default=str)
    return f"estado-{environment}-{_now().strftime('%Y%m%d%H%M')}.json", content


def create_alignment_request(
    session: Session,
    *,
    entity_id: int,
    user: dict[str, Any],
    description: str,
    user_entity_number: int | None,
    is_owner_admin: bool,
    is_entity_admin: bool,
) -> tuple[TransportRequest, int]:
    """Request com todos os objetos que o utilizador pode transportar; os que estao noutra request aberta ficam de fora."""
    if not (is_owner_admin or is_entity_admin):
        raise TransportError("Só o administrador da entidade pode criar a request de alinhamento.")
    refs = [ref for ref in all_object_refs(session) if is_owner_admin or ref.owner_entity_number == user_entity_number]
    locked = {(ref.object_type, ref.object_key, ref.owner_entity_number) for ref, _other in find_locked_objects(session, refs, -1)}
    free = [ref for ref in refs if (ref.object_type, ref.object_key, ref.owner_entity_number) not in locked]
    if not free:
        raise TransportError("Não há objetos livres para a request de alinhamento.")
    transport = create_request(session, entity_id=entity_id, user=user, description=description)
    register_objects(session, transport, free, int(user["id"]))
    return transport, len(locked)
