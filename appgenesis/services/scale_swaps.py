"""Solicitar troca numa escala já confirmada (docs/specs/minhas-escalas-v1.md, "Solicitar troca").

Quem confirmou e afinal não pode pede a troca. Os colegas com a mesma função, que podem servir nesse dia, veem o
pedido no Home e no sino; o primeiro que aceitar fica com o lugar, já confirmado. O pedido vive no registo de
origem (SWAP_REQUEST_KEY), por isso trocar a pessoa ou a data à mão também o fecha. Quem pediu recebe depois o aviso
"Troca aceite" (SWAP_ACCEPTED_KEY), até carregar em OK ou a data passar. Ligado por configuração:

  menu da vista:     own_records_view.swap = {title, leader_days}

Nada aqui faz commit.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services import access_filter
from appgenesis.services.auto_scale.drafts import _lock_departments
from appgenesis.services.auto_scale.engine import Person, ScaleInput, Service, date_block
from appgenesis.services.auto_scale.loader import AUTO_SCALE_KEY, ScaleConfigError, load_menu_config, load_scale_input
from appgenesis.services.expiry_records import is_expired_v1
from appgenesis.services.own_records_view import (
    SWAP_ACCEPTED_KEY,
    SWAP_REQUEST_KEY,
    _is_mine,
    _text,
    _viewer,
    own_records_config,
    swap_config,
)
from appgenesis.services.process_records_service import STATE_ACTIVE, update_process_record

DEFAULT_TITLE = "Solicitação de troca"
DEFAULT_LEADER_DAYS = 7
ACCEPTED_TITLE = "Troca aceite"
# O descanso de 7 dias orienta a geração da escala; não impede quem se oferece para ajudar.
_ALLOWED_BLOCKS = {"", "rest"}


def can_answer_v1(
    session: Session, *, entity_id: Optional[int], user_id: Optional[int], menu_key: str, menu_config: Any
) -> bool:
    """Pedir e aceitar são respostas: exigem Editar no menu e o campo da resposta alterável."""
    config = own_records_config(menu_config)
    if config is None or entity_id is None or user_id is None:
        return False
    scope = {"entity_id": entity_id, "user_id": user_id, "menu_key": menu_key}
    if not access_filter.can_act_on_menu_v1(session, action="editar", **scope):
        return False
    levels = access_filter.object_field_levels_v1(session, **scope)
    return levels is None or bool(levels.get(config["answer"]))


# ###################################################################################
# (1) PEDIDOS EM ABERTO
# ###################################################################################
def _is_open(config: dict[str, Any], values: dict[str, Any]) -> bool:
    return (
        bool(values.get(SWAP_REQUEST_KEY)) and bool(_text(values.get(config["person"])))
        and _text(values.get(config["answer"])) == _text(config["confirmed"])
        and bool(values.get(config["date"])) and not is_expired_v1(values, config["date"])
    )


def _records_with(session: Session, entity_id: int, config: dict[str, Any], key: str) -> list[tuple[str, dict[str, Any]]]:
    rows = session.execute(
        select(ProcessRecord.record_id, ProcessRecord.values_json).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == config["menu"],
            ProcessRecord.state == STATE_ACTIVE, ProcessRecord.values_json.contains(key, autoescape=True),
        )
    )
    return [(record_id, json.loads(raw or "{}")) for record_id, raw in rows]


def _open_requests(session: Session, entity_id: int, config: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(registo, valores) por ordem de data."""
    found = _records_with(session, entity_id, config, SWAP_REQUEST_KEY)
    return sorted(
        ((record_id, values) for record_id, values in found if _is_open(config, values)),
        key=lambda item: (str(item[1][config["date"]]), _text(item[1][config["person"]]).casefold()),
    )


def _notices(values: dict[str, Any]) -> list[dict[str, str]]:
    """Trocas aceites deste lugar que quem pediu ainda não viu: [{from, to, date, role}]."""
    return json.loads(values.get(SWAP_ACCEPTED_KEY) or "[]")


def _notice_is_mine(config: dict[str, Any], viewer: Any, values: dict[str, Any], notice: dict[str, str]) -> bool:
    """A mesma regra de "a escala é minha", com a pessoa e a data que lá estavam quando pediu."""
    return _is_mine(config, viewer, {**values, config["person"]: notice["from"], config["date"]: notice["date"]})


def _accepted_rows(session: Session, entity_id: int, user_id: int, config: dict[str, Any]) -> list[dict[str, Any]]:
    """As minhas trocas que alguém aceitou, por ordem de data."""
    records = _records_with(session, entity_id, config, SWAP_ACCEPTED_KEY)
    if not records:
        return []
    viewer = _viewer(session, entity_id, user_id)
    mine = [
        (notice["date"], record_id, notice) for record_id, values in records for notice in _notices(values)
        if _notice_is_mine(config, viewer, values, notice)
    ]
    # A última célula não se mostra no sino.
    return [
        {"record_id": record_id, "section_key": "",
         "cells": [f"{notice['to']} ficou com {date.fromisoformat(day):%d/%m}", notice["role"], "-"]}
        for day, record_id, notice in sorted(mine, key=lambda item: item[:2])
    ]


def list_department_swaps(
    session: Session, *, entity_id: int, menu_config: Any, departments: Iterable[str], today: date, role_key: str = "",
) -> list[dict[str, Any]]:
    """Para o líder: pedidos por aceitar destes departamentos, incluindo os dele. urgent: chegou a hora de decidir.
    role_key: campo da função na escala; cada pedido leva a função do lugar pedido."""
    config, swap = own_records_config(menu_config), swap_config(menu_config)
    if not swap or not config.get("department"):
        return []
    led = {_text(name).casefold() for name in departments}
    days = swap.get("leader_days")
    days = DEFAULT_LEADER_DAYS if days is None else int(days)
    result = []
    for record_id, values in _open_requests(session, entity_id, config):
        department, when = _text(values.get(config["department"])), date.fromisoformat(values[config["date"]][:10])
        if department.casefold() in led:
            result.append({
                "name": _text(values[config["person"]]), "date": when, "department": department,
                "role": _text(values.get(role_key)) if role_key else "",
                "record_id": record_id, "menu_key": config["menu"], "title": swap.get("title") or DEFAULT_TITLE,
                "urgent": (when - today).days <= days,
            })
    return result


# ###################################################################################
# (2) QUEM PODE FICAR COM O LUGAR
# ###################################################################################
def _my_departments(session: Session, entity_id: int, user_id: int) -> tuple[Optional[int], dict[str, int]]:
    """(pessoa na entidade, {departamento em minúsculas: id}) de quem está a ver."""
    link = EntityDepartmentMembership
    rows = session.execute(
        select(EntityMember.id, Department.id, Department.name)
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .join(link, (link.entity_id == EntityMember.entity_id) & (link.entity_member_id == EntityMember.id))
        .join(Department, (Department.entity_id == link.entity_id) & (Department.id == link.department_id))
        .where(
            User.id == int(user_id), EntityMember.entity_id == int(entity_id), EntityMember.deleted_at.is_(None),
            link.is_active.is_(True), Department.is_active.is_(True),
        )
    ).all()
    return (int(rows[0][0]) if rows else None), {_text(name).casefold(): int(key) for _, key, name in rows}


def _can_serve(data: ScaleInput, person: Person, role: str, when: date) -> bool:
    services = [
        Service(item.date, item.position, item.own_department, shares=item.shares)
        for item in data.published if item.person_id == person.id
    ]
    return role in person.positions and date_block(data, person, role, when, services) in _ALLOWED_BLOCKS


class _Me:
    """O que quem está a ver pode aceitar. Só carrega um departamento quando há lá um pedido."""

    def __init__(self, session: Session, entity_id: int, user_id: int, config: dict[str, Any]):
        self.session, self.entity_id, self.config = session, int(entity_id), config
        self.member_id, self.departments = _my_departments(session, entity_id, user_id)
        self.viewer = _viewer(session, entity_id, user_id)
        self.loaded: dict[str, Optional[ScaleInput]] = {}

    def _data(self, department: str) -> Optional[ScaleInput]:
        if department not in self.loaded:
            try:
                self.loaded[department] = load_scale_input(
                    self.session, entity_id=self.entity_id, menu_key=self.config["menu"],
                    department_id=self.departments[department], start=date.today(), require_needs=False,
                ).data
            except ScaleConfigError:
                # Sem dados fiáveis ninguém aceita: o pedido fica com o líder, que o vê sempre.
                self.loaded[department] = None
        return self.loaded[department]

    def role(self, values: dict[str, Any]) -> str:
        """Função do lugar se o puder ocupar; vazio se não puder."""
        department = _text(values.get(self.config.get("department") or "")).casefold()
        if department not in self.departments or _is_mine(self.config, self.viewer, values):
            return ""
        data = self._data(department)
        person = next((p for p in data.people if p.id == self.member_id), None) if data else None
        if person is None:
            return ""
        keys = load_menu_config(self.session, entity_id=self.entity_id, menu_key=self.config["menu"])[AUTO_SCALE_KEY]
        role = _text(values.get(keys["scale"]["role"]))
        when = date.fromisoformat(values[self.config["date"]][:10])
        return role if _can_serve(data, person, role, when) else ""

    @property
    def name(self) -> str:
        return next((p.name for data in self.loaded.values() if data for p in data.people if p.id == self.member_id), "")


def swap_pending_blocks_v1(
    session: Session, *, entity_id: Optional[int], user_id: Optional[int], sidebar_menu_settings: Any,
    visible_menu_keys: Any,
) -> list[dict[str, Any]]:
    """Trocas minhas que alguém aceitou e pedidos de colegas que posso aceitar, no formato das pendências.

    Regra global, sem função de Editar: quem está no mesmo departamento e tem a função do lugar recebe o pedido.
    accept_swap volta a validar isto (departamento, função e disponibilidade) antes de gravar.
    """
    blocks = []
    for item in sidebar_menu_settings or []:
        menu_key, menu_config = str(item.get("key") or "").strip().lower(), item.get("menu_config")
        swap = swap_config(menu_config)
        if not swap or entity_id is None or user_id is None:
            continue
        config = own_records_config(menu_config)
        requests, accepted = _open_requests(session, entity_id, config), _accepted_rows(session, entity_id, user_id, config)
        if not (requests or accepted):
            continue
        base = {
            "menu_key": menu_key, "own": False, "columns": [], "href": "/users/new?menu=home#home-summary-card",
            "icon_key": (menu_config or {}).get("sidebar_icon") or "",
        }
        if accepted:
            blocks.append({**base, "label": ACCEPTED_TITLE, "title": ACCEPTED_TITLE, "accepted": True, "rows": accepted})
        if not requests:
            continue
        me, rows = _Me(session, entity_id, user_id, config), []
        for record_id, values in requests:
            role = me.role(values)
            if role:
                when = date.fromisoformat(values[config["date"]][:10])
                # A última célula não se mostra no sino.
                rows.append({"record_id": record_id, "section_key": "",
                             "cells": [_text(values[config["person"]]), dia_e_data(when), role, "-"]})
        if rows:
            title = swap.get("title") or DEFAULT_TITLE
            blocks.append({**base, "label": title, "title": title, "swap": True, "rows": rows})
    return blocks


# ###################################################################################
# (3) PEDIR, CANCELAR E ACEITAR
# ###################################################################################
def _locked(session: Session, entity_id: int, config: dict[str, Any], record_id: Any) -> tuple[Any, dict[str, Any]]:
    row = session.scalars(
        select(ProcessRecord).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == config["menu"],
            ProcessRecord.record_id == _text(record_id), ProcessRecord.state == STATE_ACTIVE,
        ).with_for_update().execution_options(populate_existing=True)
    ).first()
    return row, json.loads(row.values_json or "{}") if row is not None else {}


def _swap_settings(menu_config: Any) -> dict[str, Any]:
    if not swap_config(menu_config):
        raise ValueError("Neste menu não se pedem trocas.")
    return own_records_config(menu_config)


def request_swap(
    session: Session, *, entity_id: int, menu_config: Any, viewer_user_id: Optional[int], record_id: Any,
    cancel: bool = False,
) -> None:
    """Abre ou cancela o pedido de quem está escalado. Raises ValueError."""
    config = _swap_settings(menu_config)
    row, values = _locked(session, entity_id, config, record_id)
    if row is None or not _is_mine(config, _viewer(session, entity_id, viewer_user_id), values):
        raise ValueError("Esta escala já não é sua.")
    if cancel:
        values.pop(SWAP_REQUEST_KEY, None)
    elif _text(values.get(config["answer"])) != _text(config["confirmed"]):
        raise ValueError("Só se pede troca de uma escala confirmada.")
    else:
        values.setdefault(SWAP_REQUEST_KEY, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    update_process_record(session, entity_id=entity_id, menu_key=config["menu"], record_id=row.record_id, values=values)


def accept_swap(
    session: Session, *, entity_id: int, menu_config: Any, viewer_user_id: int, record_id: Any
) -> str:
    """Quem aceita fica com o lugar, já confirmado. Devolve a data. Raises ValueError."""
    config = _swap_settings(menu_config)
    # O mesmo bloqueio de publicar: duas aceitações, ou uma e uma publicação, nunca se cruzam.
    _lock_departments(session, entity_id)
    row, values = _locked(session, entity_id, config, record_id)
    if row is None or not _is_open(config, values):
        raise ValueError("Este pedido de troca já não está disponível.")
    me = _Me(session, entity_id, viewer_user_id, config)
    role = me.role(values)
    if not role:
        raise ValueError("Não pode ficar com esta escala: não tem esta função, está ausente ou já serve nesse dia.")
    del values[SWAP_REQUEST_KEY]
    day = values[config["date"]][:10]
    notice = {"from": _text(values[config["person"]]), "to": me.name, "date": day, "role": role}
    update_process_record(
        session, entity_id=entity_id, menu_key=config["menu"], record_id=row.record_id,
        values={
            **values, config["person"]: me.name, config["answer"]: _text(config["confirmed"]),
            SWAP_ACCEPTED_KEY: json.dumps([*_notices(values), notice], ensure_ascii=False),
        },
    )
    return f"{date.fromisoformat(day):%d/%m/%Y}"


def dismiss_accepted(
    session: Session, *, entity_id: int, menu_config: Any, viewer_user_id: int, record_id: Any
) -> None:
    """OK no aviso "Troca aceite": só quem pediu o tira, e só o seu. Raises ValueError."""
    config = _swap_settings(menu_config)
    row, values = _locked(session, entity_id, config, record_id)
    viewer, notices = _viewer(session, entity_id, viewer_user_id), _notices(values)
    kept = [notice for notice in notices if not _notice_is_mine(config, viewer, values, notice)]
    if len(kept) == len(notices):
        raise ValueError("Este aviso já não está disponível.")
    values.pop(SWAP_ACCEPTED_KEY)
    if kept:
        values[SWAP_ACCEPTED_KEY] = json.dumps(kept, ensure_ascii=False)
    update_process_record(session, entity_id=entity_id, menu_key=config["menu"], record_id=row.record_id, values=values)


__all__ = [
    "accept_swap", "can_answer_v1", "dismiss_accepted", "list_department_swaps", "request_swap",
    "swap_pending_blocks_v1",
]


# Dia da semana antes da data (Seg 17/02): ajuda a ver se e fim de semana ou meio da semana.
DIAS_DA_SEMANA = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")


def dia_e_data(day: date) -> str:
    return f"{DIAS_DA_SEMANA[day.weekday()]} {day:%d/%m}"
