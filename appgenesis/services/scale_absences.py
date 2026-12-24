"""Ausência em dias de escala (docs/specs/minhas-escalas-v1.md, "Ausências").

A ausência grava-se sempre. Enquanto a pessoa estiver na escala num desses dias, aguarda o líder, que escolhe na Home
quem fica no lugar. O estado não se grava: calcula-se da Escala, por isso qualquer forma de a alterar (Home, menu
Escala, troca entre colegas) confirma a ausência. Só se grava WAITING_KEY, para depois avisar quem a pediu.
Usa as ligações que já existem, sem configuração nova:

  menu Escala:       auto_scale.absences = {menu, start, end} e auto_scale.scale
  menu da vista:     own_records_view (de quem é cada registo da Escala)

Nada aqui faz commit.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.auto_scale.drafts import _lock_departments
from appgenesis.services.auto_scale.engine import ScaleInput, Service, candidates_for, date_block
from appgenesis.services.auto_scale.loader import AUTO_SCALE_KEY, ScaleConfigError, _date, load_scale_input
from appgenesis.services.auto_scale.publish import _check_access
from appgenesis.services.equipa_view import load_led_memberships
from appgenesis.services.own_records_view import SWAP_REQUEST_KEY, _is_mine, _text, _viewer, own_records_config
from appgenesis.services.process_records_service import STATE_ACTIVE, update_process_record

# Nos valores da ausência, fora do formulário: ficou à espera do líder e a pessoa ainda não viu a confirmação.
WAITING_KEY = "scale_absence__waiting"
WAITING, CONFIRMED = "Aguarda o líder", "Confirmada"
WAITING_REASON = "Aguarda o líder porque o colaborador já está escalado em:"
LEADER_TITLE, WAITING_TITLE, CONFIRMED_TITLE = "Ausências por confirmar", "Ausência em aberto", "Ausência confirmada"
_HOME = "/users/new?menu=home#home-summary-card"


@dataclass(frozen=True)
class _Link:
    menu: str  # menu das ausências
    start: str
    end: str
    scale_menu: str
    scale_config: dict[str, Any]
    view: dict[str, Any]
    icon_key: str

    @property
    def keys(self) -> dict[str, Any]:
        return self.scale_config[AUTO_SCALE_KEY]["scale"]


@dataclass(frozen=True)
class _Place:
    record_id: str
    values: dict[str, Any]
    date: date
    role: str
    department: str

    @property
    def text(self) -> str:
        return " · ".join(filter(None, [f"{self.date:%d/%m}", self.role, self.department]))


@dataclass(frozen=True)
class _Absence:
    record_id: str
    values: dict[str, Any]
    name: str
    start: date
    end: date
    places: tuple[_Place, ...]

    @property
    def period(self) -> str:
        return f"{self.start:%d/%m}" if self.start == self.end else f"{self.start:%d/%m} a {self.end:%d/%m}"


def _today() -> date:
    return datetime.now(ZoneInfo("Europe/Lisbon")).date()


# ###################################################################################
# (1) AUSÊNCIAS E ESCALAS NESSES DIAS
# ###################################################################################
def _links(menu_settings: Any, entity_id: Optional[int]) -> list[_Link]:
    if entity_id is None:
        return []
    menus = {str(item.get("key") or "").strip().lower(): item.get("menu_config") or {} for item in menu_settings or ()}
    views = [view for view in (own_records_config(config) for config in menus.values()) if view]
    found = []
    for scale_menu, config in menus.items():
        auto_scale = config.get(AUTO_SCALE_KEY) or {}
        absences = auto_scale.get("absences") or {}
        view = next((view for view in views if view["menu"] == scale_menu), None)
        if view and auto_scale.get("scale") and absences.get("menu") and absences.get("start"):
            found.append(_Link(
                absences["menu"], absences["start"], absences.get("end") or absences["start"], scale_menu, config, view,
                (menus.get(absences["menu"]) or {}).get("sidebar_icon") or "",
            ))
    return found


def _period(link: _Link, values: dict[str, Any]) -> Optional[tuple[date, date]]:
    start = _date(values.get(link.start))
    if start is None:
        return None
    end = _date(values.get(link.end)) or start
    return min(start, end), max(start, end)


def _scales(session: Session, entity_id: int, link: _Link) -> list[tuple[str, dict[str, Any]]]:
    rows = session.execute(
        select(ProcessRecord.record_id, ProcessRecord.values_json).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == link.scale_menu,
            ProcessRecord.state == STATE_ACTIVE,
        ).order_by(ProcessRecord.id)
    )
    return [(record_id, json.loads(raw or "{}")) for record_id, raw in rows]


def _places(
    link: _Link, scales: Iterable[tuple[str, dict[str, Any]]], viewer: Any, period: tuple[date, date]
) -> tuple[_Place, ...]:
    """Escalas da pessoa nesse período, de hoje em diante."""
    found = []
    for record_id, values in scales:
        day = _date(values.get(link.view["date"]))
        if day and period[0] <= day <= period[1] and _is_mine(link.view, viewer, values):
            found.append(_Place(
                record_id, values, day, _text(values.get(link.keys["role"])), _text(values.get(link.keys["department"]))
            ))
    return tuple(sorted(found, key=lambda place: (place.date, place.record_id)))


def _absences(
    session: Session, entity_id: int, link: _Link, *, authors: Optional[Iterable[int]] = None, record_id: str = ""
) -> list[_Absence]:
    """Ausências ativas que ainda não acabaram, por data. A ausência é de quem a criou."""
    query = select(ProcessRecord.record_id, ProcessRecord.created_by_user_id, ProcessRecord.values_json).where(
        ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == link.menu,
        ProcessRecord.state == STATE_ACTIVE, ProcessRecord.created_by_user_id.is_not(None),
    )
    if authors is not None:
        query = query.where(ProcessRecord.created_by_user_id.in_(list(authors)))
    if record_id:
        query = query.where(ProcessRecord.record_id == record_id)
    current = []
    for key, author, raw in session.execute(query):
        values = json.loads(raw or "{}")
        period = _period(link, values)
        if period and period[1] >= _today():
            current.append((period, key, int(author), values))
    if not current:
        return []
    scales = _scales(session, entity_id, link)
    viewers = {author: _viewer(session, entity_id, author) for author in {item[2] for item in current}}
    result = []
    for period, key, author, values in sorted(current, key=lambda item: item[:2]):
        places = _places(link, scales, viewers[author], period)
        # O nome sai do registo da Escala: é o que lá se vai trocar.
        name = _text(places[0].values.get(link.keys["person"])) if places else ""
        result.append(_Absence(key, values, name, *period, places))
    return result


# ###################################################################################
# (2) QUEM SE AUSENTA
# ###################################################################################
def track_absence(
    session: Session, *, entity_id: Optional[int], menu_key: str, user_id: Optional[int], values: dict[str, Any],
    menu_settings: Any,
) -> str:
    """Ao gravar: marca a ausência que fica à espera do líder e devolve o aviso. Vazio: nada a decidir.

    user_id: de quem é a ausência (quem a criou), que pode não ser quem está a gravar.
    """
    values.pop(WAITING_KEY, None)
    for link in _links(menu_settings, entity_id) if user_id is not None else []:
        period = _period(link, values) if link.menu == menu_key else None
        if period is None:
            continue
        places = _places(link, _scales(session, entity_id, link), _viewer(session, entity_id, user_id), period)
        if places:
            values[WAITING_KEY] = "1"
            more = f" e mais {len(places) - 3}" if len(places) > 3 else ""
            return (
                f"Ausência registada. Aguarde a confirmação do seu líder: está na escala em "
                f"{', '.join(place.text for place in places[:3])}{more}. Não precisa de a marcar outra vez."
            )
    return ""


def mark_absences(
    session: Session, *, entity_id: Optional[int], history_map: dict[str, list[dict[str, Any]]], menu_settings: Any
) -> None:
    """Etiqueta de estado nas ausências da lista e, ao abrir a que aguarda o líder, o motivo (dia, departamento, função)."""
    if not history_map:
        return
    for link in _links(menu_settings, entity_id):
        rows = {
            row.get("record_id"): row for row in history_map.get(link.menu) or []
            if row.get("state") == STATE_ACTIVE and row.get("created_by_user_id")
        }
        if not rows:
            continue
        for absence in _absences(session, entity_id, link, authors={row["created_by_user_id"] for row in rows.values()}):
            row = rows.get(absence.record_id)
            if row is not None:
                label, tone = (WAITING, "amarelo") if absence.places else (CONFIRMED, "verde")
                row["badge"] = {"field": link.end, "label": label, "tone": tone}
                if absence.places:
                    where = (filter(None, [f"{p.date:%d/%m}", p.department, p.role]) for p in absence.places)
                    row["notice"] = f"{WAITING_REASON} {'; '.join(' · '.join(parts) for parts in where)}."


def own_absence_blocks(
    session: Session, *, entity_id: Optional[int], user_id: Optional[int], menu_settings: Any
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
    """(confirmadas por ver, em aberto, escalas à espera do líder) de quem está a ver, no formato das pendências."""
    confirmed, waiting, covered = [], [], set()
    for link in _links(menu_settings, entity_id) if user_id is not None else []:
        done, still = [], []
        for absence in _absences(session, entity_id, link, authors=[user_id]):
            # A última célula não se mostra no sino.
            if absence.places:
                covered.update(place.record_id for place in absence.places)
                days = ", ".join(dict.fromkeys(f"{place.date:%d/%m}" for place in absence.places))
                still.append({"record_id": absence.record_id, "section_key": "",
                              "cells": [absence.period, f"escala em {days}", "-"]})
            elif absence.values.get(WAITING_KEY):
                done.append({"record_id": absence.record_id, "section_key": "", "cells": [absence.period, "-"]})
        base = {"menu_key": link.menu, "own": False, "columns": [], "href": _HOME, "icon_key": link.icon_key}
        for rows, title, kind, target in (
            (done, CONFIRMED_TITLE, "absence_confirmed", confirmed), (still, WAITING_TITLE, "absence_waiting", waiting),
        ):
            if rows:
                target.append({**base, "label": title, "title": title, kind: True, "rows": rows})
    return confirmed, waiting, covered


def dismiss_confirmed(
    session: Session, *, entity_id: int, user_id: int, menu_key: str, record_id: str, menu_settings: Any
) -> None:
    """OK no aviso "Ausência confirmada": só quem a pediu, e só depois de confirmada. Raises ValueError."""
    for link in _links(menu_settings, entity_id):
        if link.menu != menu_key or not record_id:
            continue
        for absence in _absences(session, entity_id, link, authors=[user_id], record_id=record_id):
            if not absence.places and absence.values.get(WAITING_KEY):
                values = {key: value for key, value in absence.values.items() if key != WAITING_KEY}
                update_process_record(
                    session, entity_id=entity_id, menu_key=menu_key, record_id=record_id, values=values
                )
                return
    raise ValueError("Este aviso já não está disponível.")


# ###################################################################################
# (3) LÍDER: QUEM FICA NO LUGAR
# ###################################################################################
class _Department:
    """Pessoas e serviços de um departamento, já sem as escalas de quem está ausente nesses dias."""

    def __init__(self, session: Session, entity_id: int, link: _Link, department_id: int):
        self.data: Optional[ScaleInput] = None
        for require_needs in (True, False):  # sem lugares definidos, a escala faz-se à mão: só as regras do dia
            try:
                data = load_scale_input(
                    session, entity_id=entity_id, menu_key=link.scale_menu, department_id=department_id,
                    start=_today(), require_needs=require_needs,
                ).data
            except ScaleConfigError:
                continue
            away = {person.id: person.absences for person in data.people}
            self.data = replace(data, published=tuple(
                item for item in data.published
                if not any(start <= item.date <= end for start, end in away.get(item.person_id, ()))
            ))
            return

    def options(self, link: _Link, place: _Place) -> list[dict[str, Any]]:
        """Quem pode ficar com o lugar: primeiro a escolha da rotina da escala, no fim quem não teve 7 dias de descanso."""
        if self.data is None:
            return []
        rest: dict[int, bool] = {}
        for person in self.data.people:
            services = [
                Service(item.date, item.position, item.own_department, shares=item.shares)
                for item in self.data.published if item.person_id == person.id
            ]
            block = date_block(self.data, person, place.role, place.date, services)
            if place.role in person.positions and block in {"", "rest"}:
                rest[person.id] = block == "rest"
        ranked = candidates_for(self.data, place.role, place.date, _text(place.values.get(link.keys.get("room") or "")))
        order = {person_id: at for at, person_id in enumerate(ranked)}
        people = [person for person in self.data.people if person.id in rest]
        people.sort(key=lambda p: (rest[p.id], order.get(p.id, len(order)), p.name.casefold()))
        return [
            {"id": p.id, "name": p.name, "label": f"{p.name} (menos de 7 dias de descanso)" if rest[p.id] else p.name}
            for p in people
        ]


def _led(session: Session, entity_id: int, user_id: Optional[int]) -> dict[str, int]:
    _, departments, _ = load_led_memberships(session, entity_id=entity_id, user_id=user_id)
    return {_text(name).casefold(): key for key, name in departments.items()}


def _can_edit(session: Session, entity_id: int, user_id: int, link: _Link, department: str) -> bool:
    """As mesmas permissões que teria de ter para trocar a pessoa no menu Escala."""
    try:
        _check_access(session, entity_id=entity_id, user_id=user_id, menu_key=link.scale_menu,
                      menu_config=link.scale_config, action="editar", department=department)
    except ScaleConfigError:
        return False
    return True


def list_leader_absences(
    session: Session, *, entity_id: Optional[int], user_id: Optional[int], menu_settings: Any,
    history_map: Any = None, visible: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Ausências à espera deste líder: {name, period, menu_key, record_id, places: [{options, can_edit, ...}]}."""
    links = _links(menu_settings, entity_id) if user_id is not None else []
    led = _led(session, entity_id, user_id) if links else {}
    result = []
    for link in links if led else []:
        loaded: dict[str, _Department] = {}
        allowed: dict[str, bool] = {}
        opened = {
            record.get("record_id"): record.get("section_key") or ""
            for record in (history_map or {}).get(link.scale_menu) or [] if link.scale_menu in set(visible)
        }
        for absence in _absences(session, entity_id, link):
            places = []
            for place in absence.places:
                key = place.department.casefold()
                if key not in led:
                    continue
                if key not in allowed:
                    allowed[key] = _can_edit(session, entity_id, user_id, link, place.department)
                if allowed[key] and key not in loaded:
                    loaded[key] = _Department(session, entity_id, link, led[key])
                places.append({
                    "record_id": place.record_id, "date": f"{place.date:%d/%m}", "role": place.role,
                    "department": place.department if len(led) > 1 else "", "menu_key": link.scale_menu,
                    "section_key": opened.get(place.record_id, ""), "can_open": place.record_id in opened,
                    "can_edit": allowed[key], "options": loaded[key].options(link, place) if allowed[key] else [],
                })
            if places:
                result.append({
                    "name": absence.name, "period": absence.period, "menu_key": link.scale_menu,
                    "record_id": absence.record_id, "icon_key": link.icon_key, "places": places,
                    "can_save": any(place["options"] for place in places),
                })
    return result


def leader_absence_blocks(absences: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """As mesmas ausências para o sino. Na Home têm cartão próprio."""
    if not absences:
        return []
    return [{
        "menu_key": absences[0]["menu_key"], "label": LEADER_TITLE, "title": LEADER_TITLE, "own": False, "columns": [],
        "icon_key": absences[0]["icon_key"], "href": _HOME, "bell_only": True,
        "rows": [{"record_id": a["record_id"], "section_key": "", "cells": [a["name"], a["period"], "-"]} for a in absences],
    }]


def replace_absent(
    session: Session, *, entity_id: int, user_id: int, scale_menu: str, record_id: str, choices: dict[str, str],
    menu_settings: Any,
) -> str:
    """O líder põe outra pessoa em cada lugar escolhido. Devolve a mensagem. Raises ValueError.

    choices: {registo da Escala: pessoa}. Sem pessoa, esse lugar fica por decidir. Quem entra tem ainda de confirmar.
    """
    chosen = {key: person for key, person in choices.items() if person}
    if not chosen:
        raise ValueError("Escolha quem fica no lugar.")
    # O mesmo bloqueio de publicar e de aceitar trocas: duas alterações da escala nunca se cruzam.
    _lock_departments(session, entity_id)
    link = next((link for link in _links(menu_settings, entity_id) if link.scale_menu == scale_menu), None)

    def _current() -> Optional[_Absence]:
        found = _absences(session, entity_id, link, record_id=record_id) if link and record_id else []
        return found[0] if found else None

    absence, led = _current(), _led(session, entity_id, user_id)
    places = {place.record_id: place for place in absence.places} if absence else {}
    if not set(chosen) <= set(places):
        raise ValueError("A escala mudou entretanto. Veja de novo o que falta decidir.")
    for key, person_id in chosen.items():
        place = places[key]
        department_id = led.get(place.department.casefold())
        if department_id is None or not _can_edit(session, entity_id, user_id, link, place.department):
            raise ValueError("Sem permissão para alterar a escala deste departamento.")
        # Volta a ler em cada lugar: a mesma pessoa pode ter acabado de ficar com outro.
        options = _Department(session, entity_id, link, department_id).options(link, place)
        person = next((option for option in options if str(option["id"]) == str(person_id)), None)
        if person is None:
            raise ValueError(f"A pessoa escolhida para {place.text} já não pode servir nesse dia. Escolha outra.")
        values = {k: v for k, v in place.values.items() if k not in {link.view["answer"], SWAP_REQUEST_KEY}}
        update_process_record(
            session, entity_id=entity_id, menu_key=scale_menu, record_id=key,
            values={**values, link.keys["person"]: person["name"]},
        )
        session.flush()
    left = _current().places
    if left:
        return f"Escala alterada. A ausência de {absence.name} ainda aguarda: {', '.join(p.text for p in left[:3])}."
    return f"Escala alterada. A ausência de {absence.name} está confirmada."


__all__ = [
    "WAITING_KEY", "dismiss_confirmed", "leader_absence_blocks", "list_leader_absences", "mark_absences",
    "own_absence_blocks", "replace_absent", "track_absence",
]
