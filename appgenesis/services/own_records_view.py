"""Vista "os meus registos": o que está atribuído a quem está a ver (docs/specs/minhas-escalas-v1.md).

Um menu de lista sem registos próprios: mostra os de outro menu em que a pessoa escolhida é o utilizador, de hoje
em diante, e deixa-o responder num só campo. A resposta fica no registo de origem. Tudo por configuração:

  menu da vista:     own_records_view = {menu, person, date, department, answer, confirmed, title, swap}
  menu de origem:    answer_field = {field, resets_with}
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.expiry_records import is_expired_v1
from appgenesis.services.process_records_service import STATE_ACTIVE, update_process_record

OWN_RECORDS_VIEW_KEY = "own_records_view"
ANSWER_FIELD_KEY = "answer_field"
# Dentro dos valores do registo de origem, fora do formulário: pedido de troca em aberto (scale_swaps.py).
SWAP_REQUEST_KEY = "scale_swap__request"
# Avisos "Troca aceite" que quem pediu ainda não viu.
SWAP_ACCEPTED_KEY = "scale_swap__accepted"


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _key(item: Any) -> str:
    return str((item.get("field_key") or item.get("key") or "") if isinstance(item, dict) else "").strip().lower()


def own_records_config(menu_config: Any) -> Optional[dict[str, str]]:
    """Ligação ao menu de origem, ou None se este menu não for uma vista."""
    config = menu_config.get(OWN_RECORDS_VIEW_KEY) if isinstance(menu_config, dict) else None
    return config if isinstance(config, dict) and all(config.get(k) for k in ("menu", "person", "date", "answer")) else None


def swap_config(menu_config: Any) -> dict[str, Any]:
    """Opções de "Solicitar troca", ou {} se estiver desligado. Precisa da resposta que confirma."""
    config = own_records_config(menu_config) or {}
    swap = config.get("swap")
    return swap if isinstance(swap, dict) and swap and config.get("confirmed") else {}


def _answer_config(menu_config: Any) -> dict[str, Any]:
    config = menu_config.get(ANSWER_FIELD_KEY) if isinstance(menu_config, dict) else None
    return config if isinstance(config, dict) and config.get("field") else {}


# ###################################################################################
# (1) QUE REGISTOS SÃO MEUS
# ###################################################################################
def _viewer(session: Session, entity_id: int, user_id: Optional[int]) -> tuple[str, Optional[set[str]]]:
    """(nome em minúsculas, departamentos). Departamentos só quando outra pessoa da entidade tem o mesmo nome."""
    me = session.execute(
        select(EntityMember.id, EntityMember.full_name)
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .where(User.id == user_id, EntityMember.entity_id == int(entity_id), EntityMember.deleted_at.is_(None))
        .limit(1)
    ).first() if user_id is not None else None
    name = _text(me.full_name).casefold() if me else ""
    if not name:
        return "", None
    names = session.scalars(
        select(EntityMember.full_name).where(EntityMember.entity_id == int(entity_id), EntityMember.deleted_at.is_(None))
    )
    if sum(_text(other).casefold() == name for other in names) < 2:
        return name, None
    # O registo guarda o nome: com dois iguais, só contam os departamentos onde quem está a ver serve.
    link = EntityDepartmentMembership
    departments = session.scalars(
        select(Department.name)
        .join(link, (link.entity_id == Department.entity_id) & (link.department_id == Department.id))
        .where(link.entity_id == int(entity_id), link.entity_member_id == me.id, link.is_active.is_(True))
    )
    return name, {_text(department).casefold() for department in departments}


def _is_mine(config: dict[str, str], viewer: tuple[str, Optional[set[str]]], values: dict[str, Any]) -> bool:
    name, departments = viewer
    return (
        bool(name) and _text(values.get(config["person"])).casefold() == name
        and (departments is None or _text(values.get(config.get("department") or "")).casefold() in departments)
        # Sem data não se sabe se já passou: fica de fora.
        and bool(values.get(config["date"])) and not is_expired_v1(values, config["date"])
    )


def _active_with_name(session: Session, entity_id: int, menu_key: str, name: str) -> list[dict[str, Any]]:
    """Registos ativos que podem ser desta pessoa. A lista lê-se em todas as páginas: a BD já deixa de fora os outros.

    Só se filtra por uma palavra sem acentos, que se compara igual em qualquer BD; quem decide é _is_mine.
    """
    word = max((part for part in name.split() if part.isascii() and part.isalnum()), key=len, default="")
    rows = session.scalars(
        select(ProcessRecord).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == menu_key,
            ProcessRecord.state == STATE_ACTIVE, ProcessRecord.values_json.ilike(f"%{word}%"),
        ).order_by(ProcessRecord.id)
    )
    return [
        {
            "record_id": row.record_id, "created_at": row.created_at.isoformat() if row.created_at else "",
            "state": STATE_ACTIVE, "expired": False, "values": json.loads(row.values_json or "{}"),
        }
        for row in rows
    ]


def list_own_records(
    session: Session, *, entity_id: int, menu_config: dict[str, Any], viewer_user_id: Optional[int]
) -> list[dict[str, Any]]:
    """Os meus registos ativos, de hoje em diante, por ordem de data. Só com os campos que a vista tem."""
    config = own_records_config(menu_config)
    viewer = _viewer(session, entity_id, viewer_user_id) if config else ("", None)
    if not viewer[0]:
        return []
    fields = [field for field in menu_config.get("additional_fields") or [] if isinstance(field, dict)]
    section = next((_key(field) for field in fields if field.get("field_type") == "header"), "")
    keys = {_key(field) for field in fields}
    swaps = bool(swap_config(menu_config))

    def _swap_state(values: dict[str, Any]) -> str:
        """"requested" | "available" | "": o botão que a linha mostra."""
        if not swaps or _text(values.get(config["answer"])) != _text(config["confirmed"]):
            return ""
        return "requested" if values.get(SWAP_REQUEST_KEY) else "available"

    records = [
        {
            **record,
            "section_key": section,
            # Condição "Registo do utilizador": a lista já é só de quem está a ver.
            "created_by_user_id": viewer_user_id,
            "swap": _swap_state(record["values"]),
            "swap_field": config["answer"],
            "values": {key: value for key, value in record["values"].items() if key in keys},
        }
        for record in _active_with_name(session, entity_id, config["menu"], viewer[0])
        if _is_mine(config, viewer, record["values"])
    ]
    return sorted(records, key=lambda record: str(record["values"].get(config["date"]) or ""))


def list_unconfirmed_records(
    session: Session, *, entity_id: int, menu_config: Any, departments: list[str], viewer_user_id: Optional[int],
    today: date, role_key: str = "",
) -> list[dict[str, Any]]:
    """Para o líder: registos destes departamentos, de hoje em diante, sem a resposta que confirma. Sem os dele.

    Cada linha: {name, date, department, answer, record_id, menu_key}. Sem `confirmed` na configuração, qualquer
    resposta serve.
    """
    config = own_records_config(menu_config)
    if config is None or not config.get("department"):
        return []
    led = {_text(name).casefold() for name in departments}
    mine, confirmed = _viewer(session, entity_id, viewer_user_id)[0], _text(config.get("confirmed"))

    found = []
    for record_id, raw in session.execute(
        select(ProcessRecord.record_id, ProcessRecord.values_json).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == config["menu"],
            ProcessRecord.state == STATE_ACTIVE,
        )
    ):
        values = json.loads(raw or "{}")
        name, department = _text(values.get(config["person"])), _text(values.get(config["department"]))
        answer = _text(values.get(config["answer"]))
        role = _text(values.get(role_key)) if role_key else ""
        try:
            when = date.fromisoformat(_text(values.get(config["date"]))[:10])
        except ValueError:
            continue
        if (
            when < today or not name or name.casefold() == mine or department.casefold() not in led
            or (answer and (not confirmed or answer == confirmed))
        ):
            continue
        found.append({
            "name": name, "date": when, "department": department, "answer": answer, "record_id": record_id,
            "menu_key": config["menu"], "role": role,
        })
    return sorted(found, key=lambda row: (row["date"], row["name"].casefold(), row["department"]))


# ###################################################################################
# (2) RESPONDER
# ###################################################################################
def save_own_answer(
    session: Session, *, entity_id: int, menu_config: dict[str, Any], viewer_user_id: Optional[int], record_id: Any,
    answer: Any,
) -> bool:
    """Grava a resposta no registo de origem, sem tocar no resto. False: o registo não é de quem responde.

    Raises ValueError se a resposta não for uma opção da lista.
    """
    config = own_records_config(menu_config)
    if config is None:
        return False
    row = session.scalars(
        select(ProcessRecord).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == config["menu"],
            ProcessRecord.record_id == _text(record_id), ProcessRecord.state == STATE_ACTIVE,
        ).with_for_update()
    ).first()
    values = json.loads(row.values_json or "{}") if row is not None else {}
    if row is None or not _is_mine(config, _viewer(session, entity_id, viewer_user_id), values):
        return False
    field = next((f for f in menu_config.get("additional_fields") or [] if _key(f) == config["answer"]), {})
    clean = _text(answer)
    if clean not in {_text(option) for option in field.get("manual_list_items") or []}:
        raise ValueError(f"{field.get('label') or config['answer']}: escolha uma opção da lista.")
    if clean != _text(config.get("confirmed")):
        # Já não confirma: passa a ser o líder a trocar, e o pedido aos colegas fecha.
        values.pop(SWAP_REQUEST_KEY, None)
    return update_process_record(
        session, entity_id=entity_id, menu_key=config["menu"], record_id=row.record_id,
        values={**values, config["answer"]: clean},
    )


def keep_answer(menu_config: Any, values: dict[str, Any], stored_values: dict[str, Any]) -> None:
    """Menu de origem: a resposta é só da pessoa. Quem edita não a muda; trocar a pessoa ou a data limpa-a.

    O pedido de troca acompanha a resposta. O aviso de troca aceite conta o que já aconteceu: fica sempre.
    """
    config = _answer_config(menu_config)
    if not config:
        return
    same = all(_text(values.get(k)) == _text(stored_values.get(k)) for k in config.get("resets_with") or [])
    for key in (config["field"], SWAP_REQUEST_KEY, SWAP_ACCEPTED_KEY):
        values.pop(key, None)
        if (same or key == SWAP_ACCEPTED_KEY) and stored_values.get(key):
            values[key] = stored_values[key]


# ###################################################################################
# (3) FORMULÁRIO
# ###################################################################################
def mark_answer_fields(menu_setting: dict[str, Any]) -> None:
    """Na vista só a resposta se altera; no menu de origem, tudo menos ela."""
    menu_config = menu_setting.get("menu_config")
    view, answer = own_records_config(menu_config), _answer_config(menu_config).get("field")
    if view is None and not answer:
        return
    if view is not None:
        menu_setting[OWN_RECORDS_VIEW_KEY] = True
        menu_setting["hide_inactive_records"] = True
    for list_key in ("process_visible_field_rows", "process_field_options", "process_additional_fields"):
        items = menu_setting.get(list_key)
        if isinstance(items, list):
            menu_setting[list_key] = [
                {**item, "object_readonly": True}
                if isinstance(item, dict) and str(item.get("field_type") or "").lower() not in {"header", "group"}
                and (_key(item) != view["answer"] if view is not None else _key(item) == answer)
                else item
                for item in items
            ]


__all__ = [
    "SWAP_ACCEPTED_KEY", "SWAP_REQUEST_KEY", "swap_config",
    "keep_answer", "list_own_records", "list_unconfirmed_records", "mark_answer_fields", "own_records_config",
    "save_own_answer",
]


# Dia da semana antes da data (Seg 17/02): ajuda a ver se e fim de semana ou meio da semana.
DIAS_DA_SEMANA = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")


def dia_e_data(day: date) -> str:
    return f"{DIAS_DA_SEMANA[day.weekday()]} {day:%d/%m}"
