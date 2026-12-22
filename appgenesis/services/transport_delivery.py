"""Entrega autenticada de requests liberadas entre staging e produção."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.config.settings import app_environment
from appgenesis.models.entity import Entity
from appgenesis.models.transport import TransportImport, TransportRequest
from appgenesis.services.transport_imports import MAX_TRANSPORT_FILE_BYTES_V1, _canonical, _sha256, build_transport_file, parse_transport_file
from appgenesis.services.transport_requests import TransportError

DELIVERY_PATH_V1 = "/internal/transportes/receive-v1"
DELIVERY_TOLERANCE_SECONDS_V1 = 300


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, new_url):
        return None


def _secret() -> bytes:
    value = os.getenv("TRANSPORT_SHARED_SECRET", "").strip()
    if len(value) < 32:
        raise TransportError("O envio direto está indisponível: falta configurar a chave de transporte nos dois ambientes.")
    return value.encode("utf-8")


def _peer_url(destination: str) -> str:
    if destination not in {"staging", "production"} or destination == app_environment():
        raise TransportError("O destino tem de ser o outro ambiente.")
    url = os.getenv(f"TRANSPORT_PEER_URL_{destination.upper()}", "").strip().rstrip("/")
    try:
        parsed = urlsplit(url)
        valid = parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None and not parsed.query and not parsed.fragment
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise TransportError(f"O endereço HTTPS de {destination} não está configurado.")
    return url + DELIVERY_PATH_V1


def deliver_request(session: Session, *, request_id: int, entity_id: int, destination: str) -> TransportRequest:
    transport = session.get(TransportRequest, int(request_id))
    if transport is None or transport.entity_id != entity_id or transport.status != "liberada":
        raise TransportError("Request liberada não encontrada nesta entidade.")
    if transport.destination_environment != destination or not transport.delivery_id:
        raise TransportError("O destino da request não confere com a entrega guardada.")
    _, content = build_transport_file(session, request_id=transport.id, entity_id=entity_id)
    envelope = {"delivery_id": transport.delivery_id, "destination": destination, "file": json.loads(content)}
    body = _canonical(envelope).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(_secret(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    request = urllib.request.Request(
        _peer_url(destination), data=body, method="POST",
        headers={"Content-Type": "application/json", "X-Transport-Timestamp": timestamp, "X-Transport-Signature": signature},
    )
    try:
        opener = urllib.request.build_opener(_NoRedirectHandler)
        with opener.open(request, timeout=12) as response:
            if response.status != 202:
                raise TransportError("O ambiente de destino não confirmou a receção.")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TransportError(f"Falha no envio para {destination}: {str(exc)[:300]}") from exc
    transport.delivery_status = "recebida"
    transport.delivery_error = None
    session.flush()
    return transport


def receive_delivery(session: Session, *, raw: bytes, timestamp: str, signature: str) -> TransportImport:
    if len(raw) > MAX_TRANSPORT_FILE_BYTES_V1 + 1024:
        raise TransportError("Entrega demasiado grande.")
    try:
        sent_at = int(timestamp)
    except (TypeError, ValueError):
        raise TransportError("Timestamp de entrega inválido.")
    if abs(int(time.time()) - sent_at) > DELIVERY_TOLERANCE_SECONDS_V1:
        raise TransportError("A janela de segurança da entrega expirou.")
    expected = hmac.new(_secret(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise TransportError("Assinatura da entrega inválida.")
    try:
        envelope = json.loads(raw.decode("utf-8"))
        delivery_id = str(UUID(str(envelope["delivery_id"])))
        destination = str(envelope["destination"])
        file_body = envelope["file"]
    except (ValueError, TypeError, KeyError, UnicodeDecodeError):
        raise TransportError("Envelope de transporte inválido.")
    environment = app_environment()
    if environment not in {"staging", "production"} or destination != environment:
        raise TransportError("A entrega foi enviada para outro ambiente.")
    content = json.dumps(file_body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    body = parse_transport_file(content)
    expected_source = "production" if environment == "staging" else "staging"
    if body.get("environment") != expected_source:
        raise TransportError("O ambiente de origem não é o ambiente oposto configurado.")
    existing = session.execute(select(TransportImport).where(TransportImport.delivery_id == delivery_id)).scalar_one_or_none()
    checksum = _sha256(body)
    if existing is not None:
        if existing.file_sha256 != checksum:
            raise TransportError("O identificador desta entrega já foi usado com outro conteúdo.")
        return existing
    entity_number = body.get("entity_number")
    entity = session.execute(select(Entity).where(Entity.entity_number == entity_number)).scalars().first()
    if entity is None:
        raise TransportError("A entidade de destino correspondente não existe.")
    record = TransportImport(
        request_code=str(body["code"])[:12], source_environment=str(body["environment"])[:20],
        description=str(body.get("description") or "")[:200], file_sha256=checksum,
        content=json.dumps(file_body, ensure_ascii=False, separators=(",", ":")), status="recebida",
        entity_id=entity.id, imported_by_user_id=0,
        imported_by_name=f"Entrega direta de {body['environment']}", delivery_id=delivery_id,
    )
    session.add(record)
    session.flush()
    return record
