"""Acompanhamento dos resumos da Agenda, sem guardar conteúdo ou destinatários."""
import hashlib
import json
import re
from uuid import uuid4

from sqlalchemy import func, select

from appgenesis.db.session import SessionLocal
from appgenesis.models.entity_menu_data import EntityMenuData
from appgenesis.services.whatsapp import send_whatsapp_template_message


################################################################################
# (1) CORRELAÇÃO DO PEDIDO E DO WEBHOOK ASSINADO
################################################################################

_MENU = "agenda"
_PREFIX = "wa-agenda-"
_ORDER = {"sending": 0, "unconfirmed": 1, "accepted": 2, "sent": 3, "failed": 4,
          "delivered": 5, "read": 6}


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _find(session, reference, mid):
    query = select(EntityMenuData).where(EntityMenuData.menu_key == _MENU)
    if reference:
        if not re.fullmatch(_PREFIX + "[a-f0-9]{32}", reference):
            return None
        query = query.where(EntityMenuData.data_key == reference)
    else:
        query = query.where(EntityMenuData.data_key.startswith(_PREFIX),
                            EntityMenuData.data.contains(_digest(mid)))
    rows = session.scalars(query.limit(2).with_for_update().execution_options(populate_existing=True)).all()
    return rows[0] if len(rows) == 1 else None


def _advance(row, mid, status, code=None):
    state = json.loads(row.data)
    if _ORDER[status] <= _ORDER[state["status"]]:
        return
    state.update(status=status, message_hash=_digest(mid) if mid else "",
                 error_code=code if type(code) is int and status in {"failed", "unconfirmed"} else None)
    row.data = json.dumps(state)
    row.updated_at = func.now()


def record_agenda_status(session, value, item, mid):
    metadata = value.get("metadata")
    if not isinstance(metadata, dict) or not metadata.get("phone_number_id"):
        return False
    status = str(item.get("status") or "").lower()
    if status == "undelivered":
        status = "failed"
    if status not in {"sent", "delivered", "read", "failed"}:
        return False
    ref = str(item.get("biz_opaque_callback_data") or "")
    row = _find(session, ref, mid)
    if row is None:
        return False
    state = json.loads(row.data)
    if state["sender_hash"] != _digest(str(metadata["phone_number_id"])):
        return False
    if state.get("message_hash") and state["message_hash"] != _digest(mid):
        return False
    errors = item.get("errors")
    error = errors[0] if isinstance(errors, list) and errors and isinstance(errors[0], dict) else {}
    _advance(row, mid, status, error.get("code"))
    session.flush()
    return True


################################################################################
# (2) UMA TENTATIVA POR CHAMADA, SEM REPETIR APÓS ERRO DE REDE
################################################################################

def send_agenda_message(entity_id, channel, recipient, message, **credentials):
    reference = _PREFIX + uuid4().hex
    with SessionLocal() as session:
        session.add(EntityMenuData(
            entity_id=entity_id, menu_key=_MENU, data_key=reference,
            data=json.dumps(dict(status="sending", channel=channel,
                                 sender_hash=_digest(credentials["phone_number_id"].strip()))),
        ))
        session.commit()
    success, mid, error = send_whatsapp_template_message(
        recipient, message, callback_reference=reference, **credentials,
    )
    with SessionLocal() as session:
        row = _find(session, reference, mid)
        if row is not None and row.entity_id == entity_id:
            state = json.loads(row.data)
            if not state.get("message_hash") or state["message_hash"] == _digest(mid):
                match = re.match(r"^Meta #(\d+)\b", error or "")
                _advance(row, mid, "accepted" if success and mid else "unconfirmed",
                         int(match[1]) if match else None)
                session.commit()
    return success, mid, error
