"""Dados da escala automática a partir da configuração da app (docs/specs/escala-automatica-v1.md, 4.4).

Só lê. Os menus, os campos e os textos das listas vêm de menu_config["auto_scale"] do menu Escala; sem essa
configuração não há escala automática. Cria-se com scripts/escala_automatica_v1.py.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.menu_settings import _menu_rows_for_entity, _parse_menu_config
from appgenesis.models import User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.auto_scale.engine import GAP_INTENTS, Need, Person, Published, ScaleInput
from appgenesis.services.contactos_view import STATE_STORAGE_KEY
from appgenesis.services.department_memberships import list_department_role_values, split_positions
from appgenesis.services.process_records_service import STATE_ACTIVE
from appgenesis.services.support_account import is_support_account_email

AUTO_SCALE_KEY = "auto_scale"
# Dentro dos valores de um registo publicado pela escala automática, fora do formulário: de onde veio.
ORIGIN_KEY = "auto_scale__origin"
# Com quem uma função se acumula na mesma data (menu_config["auto_scale"]["sharing"]["options"]).
SHARES_NONE, SHARES_OWN, SHARES_ANY = "none", "own", "any"


class ScaleConfigError(ValueError):
    """Falta configuração, ou um valor gravado não tem significado na configuração."""


@dataclass(frozen=True)
class LoadedScale:
    data: ScaleInput
    department: str
    names: dict[int, str]
    missing_availability: tuple[int, ...]  # contam com a disponibilidade por defeito


@dataclass(frozen=True)
class KeptPlace:
    """Lugar do rascunho que não muda ao gerar de novo. person vazio: fica por preencher de propósito."""

    date: date
    position: str
    room: str = ""
    person: str = ""


def load_menu_config(session: Session, *, entity_id: int, menu_key: str) -> dict[str, Any]:
    """Configuração do menu Escala, já com a ligação. Raises ScaleConfigError."""
    for row in _menu_rows_for_entity(session, int(entity_id)):
        if row.menu_key == menu_key:
            menu_config = _parse_menu_config(row.menu_config)
            config = menu_config.get(AUTO_SCALE_KEY)
            if isinstance(config, dict) and config:
                return menu_config
    raise ScaleConfigError("A escala automática não está configurada neste menu.")


def load_auto_scale_config(session: Session, *, entity_id: int, menu_key: str) -> dict[str, Any]:
    return load_menu_config(session, entity_id=entity_id, menu_key=menu_key)[AUTO_SCALE_KEY]


# ###################################################################################
# (1) LEITURA E TEXTOS
# ###################################################################################
def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _date(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(_text(value)[:10])
    except ValueError:
        return None


def _number(options: dict[str, int], value: Any, what: str) -> int:
    text = _text(value)
    if text not in options:
        raise ScaleConfigError(f'{what}: "{text}" não está na configuração da escala automática.')
    return int(options[text])


def _active_records(session: Session, entity_id: int, menu_key: str) -> list[tuple[Optional[int], dict[str, Any]]]:
    """Estado gravado, não o calculado: um registo vencido continua a contar para o descanso e as ausências."""
    rows = session.execute(
        select(ProcessRecord.created_by_user_id, ProcessRecord.values_json)
        .where(
            ProcessRecord.entity_id == int(entity_id),
            ProcessRecord.menu_key == str(menu_key),
            ProcessRecord.state == STATE_ACTIVE,
        )
        .order_by(ProcessRecord.id)
    ).all()
    return [(author, json.loads(values or "{}")) for author, values in rows]


# ###################################################################################
# (2) PESSOAS
# ###################################################################################
def _absences(session: Session, entity_id: int, config: dict[str, Any]) -> dict[int, list[tuple[date, date]]]:
    """{pessoa na app antiga: períodos}. A ausência é de quem a criou."""
    start_key, end_key = config["start"], config.get("end") or config["start"]
    periods: dict[int, list[tuple[date, date]]] = {}
    for author, values in _active_records(session, entity_id, config["menu"]):
        start = _date(values.get(start_key))
        if author is not None and start is not None:
            periods.setdefault(int(author), []).append((start, _date(values.get(end_key)) or start))
    members = session.execute(select(User.id, User.member_id).where(User.id.in_(periods))).all() if periods else []
    result: dict[int, list[tuple[date, date]]] = {}
    for user_id, member_id in members:
        if member_id is not None:
            result.setdefault(int(member_id), []).extend(periods[int(user_id)])
    return result


def _people(
    session: Session, entity_id: int, department_id: int, config: dict[str, Any]
) -> tuple[list[Person], tuple[int, ...]]:
    link = EntityDepartmentMembership
    rows = session.execute(
        select(link, EntityMember)
        .join(EntityMember, (EntityMember.entity_id == link.entity_id) & (EntityMember.id == link.entity_member_id))
        .where(
            link.entity_id == int(entity_id),
            link.department_id == int(department_id),
            link.is_active.is_(True),
            EntityMember.deleted_at.is_(None),
        )
        .order_by(EntityMember.id, link.id)
    ).all()
    by_member: dict[int, tuple[EntityMember, list[EntityDepartmentMembership]]] = {}
    for membership, member in rows:
        if is_support_account_email(member.email):
            continue
        if str((member.profile_custom_fields or {}).get(STATE_STORAGE_KEY) or "") == "inativo":
            continue
        by_member.setdefault(int(member.id), (member, []))[1].append(membership)

    absences = _absences(session, entity_id, config["absences"]) if config.get("absences") else {}
    availability, on_call = config["availability"], set(config.get("on_call") or [])
    people, missing = [], []
    for member_id, (member, memberships) in by_member.items():
        positions = frozenset(name for row in memberships for name in split_positions(row.positions or []))
        if not positions:
            continue
        answers = [_text(row.availability) for row in memberships if _text(row.availability)]
        if not answers:
            missing.append(member_id)
        # Dois cargos no mesmo departamento: vale a disponibilidade menor.
        monthly = min((_number(availability, a, "Disponibilidade") for a in answers if a not in on_call), default=1)
        settings: dict[str, Any] = {}
        for row in memberships:
            settings = {**(row.scale_settings or {}), **settings}
        weekday, week = _text(settings.get("weekday")), _text(settings.get("preferred_week"))
        link_id = next((row.scale_link_entity_member_id for row in memberships if row.scale_link_entity_member_id), None)
        birth = member.birth_date
        people.append(Person(
            id=member_id,
            name=_text(member.full_name),
            positions=positions,
            priority=settings.get("priority"),
            monthly=monthly,
            extra=int(settings.get("extra") or 0),
            on_call=any(answer in on_call for answer in answers),
            weekday=_number(config["weekdays"], weekday, "Dia de culto") if weekday else None,
            preferred_week=_number(config["weeks"], week, "Semana preferencial") if week else 0,
            every_month=bool(settings.get("every_month")),
            communion=bool(settings.get("communion")),
            link=int(link_id) if link_id else None,
            birthday=(birth.month, birth.day) if birth else None,
            absences=tuple(sorted(absences.get(int(member.legacy_member_id or 0), ()))),
        ))
    repeated = [name for name, count in Counter(person.name.casefold() for person in people).items() if count > 1]
    if repeated:
        # A Escala guarda o nome: com dois iguais não se sabe de quem é cada registo.
        raise ScaleConfigError("Há pessoas com o mesmo nome neste departamento. Corrija os nomes antes de gerar.")
    return people, tuple(missing)


# ###################################################################################
# (3) LUGARES, FUNÇÕES QUE SE ACUMULAM E ESCALA PUBLICADA
# ###################################################################################
def _of_department(rows: Iterable[tuple[Any, dict[str, Any]]], key: str, department: str) -> list[dict[str, Any]]:
    return [values for _, values in rows if _text(values.get(key)).casefold() == department.casefold()]


def _needs(session: Session, entity_id: int, department: str, config: dict[str, Any]) -> list[Need]:
    keys = config["slots"]
    needs = []
    for values in _of_department(_active_records(session, entity_id, keys["menu"]), keys["department"], department):
        quantity = _text(values.get(keys["quantity"]))
        if not quantity.isdigit():
            raise ScaleConfigError(f'Quantidade de pessoas: "{quantity}" não é um número.')
        needs.append(Need(
            position=_text(values.get(keys["role"])),
            weekday=_number(config["weekdays"], values.get(keys["weekday"]), "Dia da semana"),
            week=_number(config["weeks"], values.get(keys["week"]), "Semana do mês"),
            room=_text(values.get(keys.get("room") or "")),
            quantity=int(quantity),
        ))
    return sorted(needs, key=lambda n: (n.position.casefold(), n.weekday, n.week, n.room))


def _sharing(session: Session, entity_id: int, config: dict[str, Any]) -> dict[tuple[str, str], str]:
    """{(departamento em minúsculas, função): com quem se acumula}. Função por marcar não se acumula."""
    keys = config.get("sharing")
    if not keys:
        return {}
    result = {}
    values = list_department_role_values(session, entity_id=entity_id, value_key=keys["field"])
    for (department, role), value in values.items():
        text = _text(value)
        if text and text not in keys["options"]:
            raise ScaleConfigError(f'Acumular funções: "{text}" não está na configuração da escala automática.')
        result[(_text(department).casefold(), _text(role))] = keys["options"].get(text, SHARES_NONE)
    return result


def _published(
    records: list[dict[str, Any]], department: str, keys: dict[str, str], people: list[Person],
    sharing: dict[tuple[str, str], str],
) -> list[Published]:
    by_name = {person.name.casefold(): person.id for person in people}
    result = []
    for values in records:
        day = _date(values.get(keys["date"]))
        if day is None:
            continue
        owner, position = _text(values.get(keys["department"])).casefold(), _text(values.get(keys["role"]))
        own = owner == department.casefold()
        person_id = by_name.get(_text(values.get(keys["person"])).casefold())
        if own or person_id is not None:
            result.append(Published(
                date=day, position=position, person_id=person_id,
                room=_text(values.get(keys.get("room") or "")), own_department=own,
                shares=not own and sharing.get((owner, position)) == SHARES_ANY,
            ))
    return result


def _history(
    records: list[dict[str, Any]], department: str, keys: dict[str, str], people: list[Person]
) -> dict[str, dict[Any, tuple[int, ...]]]:
    """Fila, Ceia e lacunas já publicadas. Só contam registos ativos que vieram da escala automática."""
    by_name = {person.name.casefold(): person.id for person in people}
    found = []
    for values in _of_department(((None, values) for values in records), keys["department"], department):
        day, origin = _date(values.get(keys["date"])), json.loads(values.get(ORIGIN_KEY) or "null")
        if day is not None and origin:
            found.append((day, origin["at"], values, origin))
    turns, owed, paid, communion, gaps = ({} for _ in range(5))
    for day, _, values, origin in sorted(found, key=lambda item: item[:2]):
        position = _text(values.get(keys["role"]))
        group = position, day.weekday()
        planned = by_name.get(_text(origin["person"]).casefold())
        served = by_name.get(_text(values.get(keys["person"])).casefold())
        if origin["turn"]:
            waiting, spent = owed.setdefault(group, []), paid.setdefault(group, [])
            if planned is not None:
                turns.setdefault(group, []).append(planned)
            if planned == served:
                waiting[:] = [person for person in waiting if person != served]
                spent[:] = [person for person in spent if person != served]
            else:
                # Troca à mão: a vez é de quem ficou; quem saiu continua à espera. Duas trocas cruzadas anulam-se.
                for person, mine, other in ((planned, waiting, spent), (served, spent, waiting)):
                    if person in other:
                        other.remove(person)
                    elif person is not None and person not in mine:
                        mine.append(person)
        if served is not None and origin["communion"]:
            communion.setdefault(position, []).append(served)
        elif served is not None and origin["intent"] in GAP_INTENTS:
            gaps.setdefault(group, []).append(served)
    parts = {"turns": turns, "owed": owed, "paid": paid, "communion_history": communion, "gap_history": gaps}
    return {name: {key: tuple(ids) for key, ids in part.items() if ids} for name, part in parts.items()}


# ###################################################################################
# (4) DEPARTAMENTO COMPLETO
# ###################################################################################
def load_scale_input(
    session: Session, *, entity_id: int, menu_key: str, department_id: int, start: date,
    closed_dates: Iterable[date] = (), kept: Iterable[KeptPlace] = (), require_needs: bool = True,
) -> LoadedScale:
    """Tudo o que o motor precisa de um departamento. Raises ScaleConfigError.

    require_needs=False: só pessoas e serviços, para um departamento escalado à mão (sem lugares definidos).
    """
    config = load_auto_scale_config(session, entity_id=entity_id, menu_key=menu_key)
    department = session.scalar(
        select(Department.name).where(
            Department.entity_id == int(entity_id), Department.id == int(department_id), Department.is_active.is_(True)
        )
    )
    if department is None:
        raise ScaleConfigError("Departamento não encontrado.")
    department = _text(department)
    people, missing = _people(session, entity_id, department_id, config)
    needs = _needs(session, entity_id, department, config) if require_needs else []
    if require_needs and not needs:
        raise ScaleConfigError("Este departamento ainda não tem lugares da escala.")
    sharing = _sharing(session, entity_id, config)
    levels = {role: level for (owner, role), level in sharing.items() if owner == department.casefold()}
    communion = config.get("communion")
    by_name = {person.name.casefold(): person.id for person in people}
    records = [values for _, values in _active_records(session, entity_id, menu_key)]
    held = tuple(Published(k.date, k.position, by_name.get(k.person.casefold()), k.room) for k in kept)
    data = ScaleInput(
        people=tuple(people),
        needs=tuple(needs),
        start=start,
        published=(*_published(records, department, config["scale"], people, sharing), *held),
        kept=held,
        shares_own=frozenset(name for name, level in levels.items() if level != SHARES_NONE),
        shares_any=frozenset(name for name, level in levels.items() if level == SHARES_ANY),
        closed_dates=frozenset(closed_dates),
        communion_day=(int(communion["weekday"]), int(communion["week"])) if communion else None,
        **_history(records, department, config["scale"], people),
    )
    return LoadedScale(data, department, {person.id: person.name for person in people}, missing)
