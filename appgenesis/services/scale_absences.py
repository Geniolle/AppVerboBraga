"""Ausência em dias de escala (docs/specs/minhas-escalas-v1.md, "Ausências").

A ausência grava-se sempre. Enquanto a pessoa estiver na escala num desses dias, aguarda o líder, que troca a pessoa
no menu Escala. O estado não se grava: calcula-se da Escala, por isso qualquer forma de a alterar (menu Escala, troca
entre colegas) confirma a ausência. Só se grava WAITING_KEY, para depois avisar quem a pediu.
Usa as ligações que já existem, sem configuração nova:

  menu Escala:       auto_scale.absences = {menu, start, end} e auto_scale.scale
  menu da vista:     own_records_view (de quem é cada registo da Escala)

Nada aqui faz commit.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import User
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.auto_scale.loader import AUTO_SCALE_KEY, _date
from appgenesis.services.equipa_view import load_led_memberships
from appgenesis.services.own_records_view import _is_mine, _text, _viewer, own_records_config
from appgenesis.services.process_records_service import STATE_ACTIVE, update_process_record

# Nos valores da ausência, fora do formulário: ficou à espera do líder e a pessoa ainda não viu a confirmação.
WAITING_KEY = "scale_absence__waiting"
# Líder confirmou a ausência sem lugares na escala: a pessoa vê "Ausência confirmada" e pode tirar o aviso.
LEADER_OK_KEY = "scale_absence__leader_ok"
# Lugares da escala onde a ausência ficou (ids) e o nome de quem se ausenta: sobrevive à troca da pessoa.
STORED_KEY = "scale_absence__places"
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
    author: int = 0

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


def is_open_absence(menu_settings: Any, *, entity_id: Optional[int], menu_key: str, values: dict[str, Any]) -> bool:
    """Registo do menu das ausências que acaba hoje ou depois: pode eliminar-se mesmo ativo."""
    for link in _links(menu_settings, entity_id):
        period = _period(link, values) if link.menu == menu_key else None
        if period and period[1] >= _today():
            return True
    return False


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
        result.append(_Absence(key, values, name, *period, places, author))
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
    values.pop(LEADER_OK_KEY, None)
    values.pop(STORED_KEY, None)
    for link in _links(menu_settings, entity_id) if user_id is not None else []:
        period = _period(link, values) if link.menu == menu_key else None
        if period is None:
            continue
        places = _places(link, _scales(session, entity_id, link), _viewer(session, entity_id, user_id), period)
        if places:
            values[WAITING_KEY] = "1"
            values[STORED_KEY] = json.dumps({
                "name": _text(places[0].values.get(link.view["person"])),
                "records": [place.record_id for place in places],
            }, ensure_ascii=False)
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
                open_ = bool(absence.places) or bool(
                    absence.values.get(WAITING_KEY) and not absence.values.get(LEADER_OK_KEY))
                label, tone = (WAITING, "amarelo") if open_ else (CONFIRMED, "verde")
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
            elif absence.values.get(WAITING_KEY) and not absence.values.get(LEADER_OK_KEY):
                still.append({"record_id": absence.record_id, "section_key": "",
                              "cells": [absence.period, "aguarda o líder", "-"]})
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
            if not absence.places and absence.values.get(LEADER_OK_KEY):
                values = {key: value for key, value in absence.values.items() if key not in (WAITING_KEY, LEADER_OK_KEY)}
                update_process_record(
                    session, entity_id=entity_id, menu_key=menu_key, record_id=record_id, values=values
                )
                return
    raise ValueError("Este aviso já não está disponível.")


# ###################################################################################
# (3) LÍDER: ESCALAS A RESOLVER
# ###################################################################################
def _led(session: Session, entity_id: int, user_id: Optional[int]) -> dict[str, int]:
    _, departments, _ = load_led_memberships(session, entity_id=entity_id, user_id=user_id)
    return {_text(name).casefold(): key for key, name in departments.items()}


def _author_in(session: Session, entity_id: int, author: int, led: set[int]) -> bool:
    """Quem pediu a ausência está num departamento que o líder lidera."""
    if not led or not author:
        return False
    return session.scalar(
        select(EntityDepartmentMembership.id)
        .join(EntityMember, (EntityMember.entity_id == EntityDepartmentMembership.entity_id)
              & (EntityMember.id == EntityDepartmentMembership.entity_member_id))
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .where(
            User.id == int(author), EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.department_id.in_(led),
            EntityDepartmentMembership.is_active.is_(True), EntityMember.deleted_at.is_(None),
        )
        .limit(1)
    ) is not None


def list_leader_absences(
    session: Session, *, entity_id: Optional[int], user_id: Optional[int], menu_settings: Any,
    history_map: Any = None, visible: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Ausências à espera deste líder: {name, period, menu_key, record_id, places: [escalas a resolver]}."""
    links = _links(menu_settings, entity_id) if user_id is not None else []
    led = _led(session, entity_id, user_id) if links else {}
    result = []
    for link in links if led else []:
        opened = {
            record.get("record_id"): record.get("section_key") or ""
            for record in (history_map or {}).get(link.scale_menu) or [] if link.scale_menu in set(visible)
        }
        for absence in _absences(session, entity_id, link):
            places = []
            if not absence.places and _open_without_place(session, entity_id, link, absence, led):
                stored = _stored(absence.values)
                for record_id in stored["records"]:
                    places.append({
                        "record_id": record_id, "name": stored["name"], "period": absence.period, "role": "",
                        "validate_date": "", "detail": absence.period, "menu_key": link.scale_menu,
                        "section_key": opened.get(record_id, ""), "can_open": record_id in opened, "row_icon": True,
                    })
            for place in absence.places:
                if place.department.casefold() not in led:
                    continue
                places.append({
                    "record_id": place.record_id, "name": absence.name, "period": absence.period, "role": place.role,
                    "validate_date": f"{place.date:%d/%m}",
                    "detail": " · ".join(filter(None, (
                        f"{place.date:%d/%m}", place.role, place.department if len(led) > 1 else "",
                    ))),
                    "menu_key": link.scale_menu, "section_key": opened.get(place.record_id, ""),
                    "can_open": place.record_id in opened, "row_icon": True,
                })
            if places:
                result.append({
                    "name": absence.name, "period": absence.period, "menu_key": link.scale_menu,
                    "record_id": absence.record_id, "icon_key": link.icon_key, "icon_menu_key": link.menu, "places": places,
                })
    return result


def _stored(values: dict[str, Any]) -> dict[str, Any]:
    """Lugares e nome guardados ao criar a ausência. Sem eles, não há escala a abrir."""
    data = json.loads(values.get(STORED_KEY) or "{}")
    return {"name": str(data.get("name") or ""), "records": [str(item) for item in data.get("records") or []]}


def _open_without_place(
    session: Session, entity_id: int, link: _Link, absence: _Absence, led: dict[str, int],
) -> bool:
    """Ausência em aberto sem lugar na escala, de quem lidera o departamento dela."""
    return bool(
        absence.values.get(WAITING_KEY) and not absence.values.get(LEADER_OK_KEY) and _stored(absence.values)["records"]
        and _author_in(session, entity_id, absence.author, set(led.values()))
    )


def waiting_place_ids(session: Session, *, entity_id: Optional[int], menu_settings: Any) -> set[str]:
    """Lugares da escala ligados a uma ausência em aberto: o líder pode simular neles."""
    ids: set[str] = set()
    if entity_id is None:
        return ids
    for link in _links(menu_settings, entity_id):
        for absence in _absences(session, entity_id, link):
            if absence.values.get(WAITING_KEY) and not absence.values.get(LEADER_OK_KEY):
                ids.update(_stored(absence.values)["records"])
    return ids


def mark_leader_saved(
    session: Session, *, entity_id: int, menu_key: str, record_id: str, user_id: Optional[int], menu_settings: Any,
) -> None:
    """Líder grava o lugar da escala com outra pessoa: a ausência de quem estava nele fica confirmada."""
    links = [link for link in _links(menu_settings, entity_id) if link.scale_menu == menu_key] if user_id else []
    if not links:
        return
    led = _led(session, entity_id, user_id)
    if not led:
        return
    for link in links:
        raw = session.scalar(
            select(ProcessRecord.values_json).where(
                ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == menu_key,
                ProcessRecord.record_id == str(record_id),
            )
        )
        if raw is None:
            continue
        scale = json.loads(raw or "{}")
        if _text(scale.get(link.view["department"])).casefold() not in led:
            continue
        person = _text(scale.get(link.view["person"])).casefold()
        for absence in _absences(session, entity_id, link):
            stored = _stored(absence.values)
            if (
                str(record_id) in stored["records"] and absence.values.get(WAITING_KEY)
                and not absence.values.get(LEADER_OK_KEY) and stored["name"].casefold() != person
            ):
                update_process_record(
                    session, entity_id=entity_id, menu_key=link.menu, record_id=absence.record_id,
                    values={**absence.values, LEADER_OK_KEY: "1"},
                )


def leader_absence_blocks(absences: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """As mesmas ausências para o sino. Na Home têm cartão próprio."""
    if not absences:
        return []
    return [{
        "menu_key": absences[0]["menu_key"], "label": LEADER_TITLE, "title": LEADER_TITLE, "own": False, "columns": [],
        "icon_key": absences[0]["icon_key"], "href": _HOME, "bell_only": True,
        "rows": [{"record_id": a["record_id"], "section_key": "", "cells": [a["name"], a["period"], "-"]} for a in absences],
    }]


__all__ = [
    "WAITING_KEY", "LEADER_OK_KEY", "STORED_KEY", "dismiss_confirmed", "mark_leader_saved", "waiting_place_ids",
    "leader_absence_blocks", "list_leader_absences", "mark_absences",
    "own_absence_blocks", "track_absence",
]
