"""Publicar o rascunho na Escala e anular a publicação (docs/specs/escala-automatica-v1.md, secção 8).

Quem publica precisa de Criar na Escala, e quem anula de Editar, nesse departamento: as mesmas permissões que
teria de ter para o fazer à mão. Cada registo publicado leva a sua origem (ORIGIN_KEY). É dela que saem a fila
da geração seguinte e o que se pode anular, por isso a Escala é a única fonte. Nada aqui faz commit.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.access_filter import (
    DEPARTMENT_RECORD_SCOPE_V1,
    can_act_on_menu_v1,
    object_field_levels_v1,
    record_scope_for_menu_v1,
)
from appgenesis.services.auto_scale.engine import EXCLUSIONS, Service, date_block, quantities_on
from appgenesis.services.auto_scale.loader import (
    AUTO_SCALE_KEY,
    ORIGIN_KEY,
    LoadedScale,
    ScaleConfigError,
    load_menu_config,
    load_scale_input,
)
from appgenesis.services.department_record_scope import load_department_record_scope_v1
from appgenesis.services.process_records_service import (
    STATE_ACTIVE,
    STATE_INACTIVE,
    create_process_record,
    list_process_records,
)
from appgenesis.services.profile import get_hidden_process_targets_from_rules
from appgenesis.services.unique_records import (
    SINGLE_SLOT_FIELDS_KEY,
    UNIQUE_FIELDS_KEY,
    normalize_unique_fields_v1,
    unique_signature_v1,
)

MAX_PROBLEMS = 5


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _mark(values: dict[str, Any], keys: dict[str, Any]) -> str:
    """Impressão dos campos da escala: se mudar, alguém alterou o registo depois de publicado."""
    linked = [_text(values.get(keys[name])) for name in sorted(keys) if isinstance(keys[name], str)]
    return hashlib.sha256(json.dumps(linked).encode()).hexdigest()[:12]


def _check_access(
    session: Session, *, entity_id: int, user_id: Optional[int], menu_key: str, menu_config: dict[str, Any],
    action: str, department: str,
) -> str:
    """Âmbito dos registos do utilizador na Escala. Raises ScaleConfigError se não puder."""
    who = {"entity_id": entity_id, "user_id": user_id, "menu_key": menu_key}
    keys = menu_config[AUTO_SCALE_KEY]["scale"]
    scope = record_scope_for_menu_v1(session, **who)
    levels = object_field_levels_v1(session, **who)
    allowed = bool(scope) and can_act_on_menu_v1(session, action=action, **who) and (
        levels is None or all(levels.get(key) for key in keys.values() if isinstance(key, str))
    )
    if allowed and scope == DEPARTMENT_RECORD_SCOPE_V1:
        allowed = load_department_record_scope_v1(
            session, process_setting={"menu_config": menu_config}, **who
        ).allows({keys["department"]: department}, None)
    if not allowed:
        raise ScaleConfigError(f"O seu perfil não permite {action} registos deste departamento na Escala.")
    return scope


# ###################################################################################
# (1) PUBLICAR
# ###################################################################################
def _scale_values(
    menu_config: dict[str, Any], loaded: LoadedScale, item_keys: dict[str, str], item: dict[str, Any]
) -> dict[str, str]:
    """Valores do registo da Escala. Raises ScaleConfigError se faltar um campo obrigatório."""
    keys = menu_config[AUTO_SCALE_KEY]["scale"]
    values = {
        keys[name]: _text(item.get(item_keys[name]))
        for name in ("person", "role", "date", "room") if keys.get(name) and item_keys.get(name)
    }
    values[keys["department"]] = loaded.department
    if keys.get("month"):
        values[keys["month"]] = keys["month_names"][date.fromisoformat(values[keys["date"]]).month - 1]
    values = {key: value for key, value in values.items() if value}
    hidden = get_hidden_process_targets_from_rules(menu_config.get("subsequent_fields"), values)
    missing = [
        str(field.get("label") or field["key"]) for field in menu_config.get("additional_fields") or []
        if field.get("is_required") and field.get("field_type") != "header"
        and field["key"] not in hidden and not values.get(field["key"])
    ]
    if missing:
        raise ScaleConfigError(f"A Escala tem campos obrigatórios que o rascunho não preenche: {', '.join(missing)}.")
    return values


class _Rules:
    """Duplicados e vaga única da Escala, contando os registos que já lá estão e os que se vão juntando."""

    def __init__(self, menu_config: dict[str, Any], records: Iterable[dict[str, Any]]):
        self.subsequent = menu_config.get("subsequent_fields")
        self.keys = [normalize_unique_fields_v1(menu_config.get(k)) for k in (UNIQUE_FIELDS_KEY, SINGLE_SLOT_FIELDS_KEY)]
        self.seen: list[set[tuple[str, ...]]] = [set(), set()]
        for record in records:
            self._add(record["values"])

    def _add(self, values: dict[str, Any]) -> None:
        for keys, seen in zip(self.keys, self.seen):
            seen.add(unique_signature_v1(keys, values))

    def problem(self, values: dict[str, Any]) -> str:
        unique, slot = (unique_signature_v1(keys, values) for keys in self.keys)
        hidden = get_hidden_process_targets_from_rules(self.subsequent, values)
        if any(unique) and unique in self.seen[0]:
            return "já existe um registo igual na Escala."
        if slot and all(slot) and not hidden.intersection(self.keys[1]) and slot in self.seen[1]:
            return "esta vaga já está ocupada na Escala."
        self._add(values)
        return ""


def publish_draft(
    session: Session, *, entity_id: int, menu_key: str, department_id: int, department: str, run_id: str,
    item_keys: dict[str, str], places: list[tuple[dict[str, Any], Optional[dict[str, Any]]]], today: date,
    user_id: Optional[int],
) -> str:
    """Cria na Escala os lugares do rascunho que têm pessoa: tudo ou nada.

    places: (valores do lugar, escolha original do motor), por ordem de data. Raises ScaleConfigError.
    """
    menu_config = load_menu_config(session, entity_id=entity_id, menu_key=menu_key)
    _check_access(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, menu_config=menu_config,
                  action="criar", department=department)
    chosen = [(item, choice) for item, choice in places if _text(item.get(item_keys["person"]))]
    ahead = [(item, choice) for item, choice in chosen if date.fromisoformat(item[item_keys["date"]]) >= today]
    if not ahead:
        raise ScaleConfigError("O rascunho não tem ninguém em datas por vir. Calcule-o primeiro.")
    loaded = load_scale_input(session, entity_id=entity_id, menu_key=menu_key, department_id=department_id, start=today)
    rows = [(_scale_values(menu_config, loaded, item_keys, item), item, choice) for item, choice in ahead]
    problems = _problems(session, entity_id, menu_key, menu_config, loaded, item_keys, rows)
    if problems:
        rest = len(problems) - MAX_PROBLEMS
        more = f" E mais {rest}." if rest > 0 else ""
        raise ScaleConfigError(
            f"Nada foi publicado. {' '.join(problems[:MAX_PROBLEMS])}{more} "
            "Gere de novo, troque a pessoa, ou marque Fixar para manter a sua escolha."
        )
    section = next((f["key"] for f in menu_config["additional_fields"] if f.get("field_type") == "header"), "")
    keys = menu_config[AUTO_SCALE_KEY]["scale"]
    for at, (values, _, choice) in enumerate(rows):
        origin = {
            "run": run_id, "at": at, "mark": _mark(values, keys), "person": (choice or {}).get("person") or "",
            "intent": (choice or {}).get("intent") or "", "turn": bool((choice or {}).get("turn")),
            "communion": bool((choice or {}).get("communion")),
        }
        create_process_record(
            session, entity_id=entity_id, menu_key=menu_key, section_key=section, created_by_user_id=user_id,
            values={**values, ORIGIN_KEY: json.dumps(origin, ensure_ascii=False)},
        )
    parts = [_count(len(rows), "registo criado", "registos criados")]
    if len(places) > len(chosen):
        parts.append(_count(len(places) - len(chosen), "lugar vazio ficou de fora", "lugares vazios ficaram de fora"))
    if len(chosen) > len(ahead):
        parts.append(_count(len(chosen) - len(ahead), "lugar de data passada ficou de fora",
                            "lugares de datas passadas ficaram de fora"))
    return ", ".join(parts)


def _problems(
    session: Session, entity_id: int, menu_key: str, menu_config: dict[str, Any], loaded: LoadedScale,
    item_keys: dict[str, str], rows: list[tuple[dict[str, str], dict[str, Any], Optional[dict[str, Any]]]],
) -> list[str]:
    """O que mudou desde que o rascunho foi calculado e revisto."""
    keys, data = menu_config[AUTO_SCALE_KEY]["scale"], loaded.data
    people = {person.name.casefold(): person for person in data.people}
    rules = _Rules(menu_config, list_process_records(session, entity_id=entity_id, menu_key=menu_key, state=STATE_ACTIVE))
    taken: dict[tuple[date, str, str], int] = defaultdict(int)
    published: dict[int, list[Service]] = defaultdict(list)
    for item in data.published:
        if item.own_department:
            taken[(item.date, item.position, item.room)] += 1
        if item.person_id is not None:
            published[item.person_id].append(Service(
                item.date, item.position, item.own_department, shares=item.shares,
            ))
    # (nome, serviço, escolhido pelo motor?) de cada lugar que se vai publicar.
    drafted = [
        (values[keys["person"]].casefold(), Service(date.fromisoformat(values[keys["date"]]), values[keys["role"]]),
         choice is not None and values[keys["person"]] == choice["person"])
        for values, _, choice in rows
    ]
    problems = []
    for at, (values, item, choice) in enumerate(rows):
        name, service, by_engine = drafted[at]
        shown, room = values[keys["person"]], values.get(keys.get("room") or "", "")
        place = (service.date, service.position, room)
        taken[place] += 1
        person = people.get(name)
        if person is None:
            problem = f"{shown} já não está neste departamento."
        elif service.position not in person.positions:
            problem = f"{shown} já não tem esta função."
        elif taken[place] > quantities_on(data.needs, service.position, service.date).get(room, 0):
            problem = "o lugar já está preenchido, ou deixou de ser preciso."
        else:
            problem = rules.problem(values)
        if not problem:
            # Uma troca à mão responde pelo seu choque: a escolha do motor não é recusada por causa dela.
            others = [s for i, (who, s, engine) in enumerate(drafted) if i != at and who == name and (engine or not by_engine)]
            services = [*published[person.id], *others]
            why = ""
            if any(s.own and s.date == service.date and s.position == service.position for s in services):
                # Nem fixado nem avisado: ninguém serve duas vezes na mesma função e data.
                why = EXCLUSIONS["same_date"]
            elif item.get(item_keys["locked"]) != "1":
                why = EXCLUSIONS.get(date_block(data, person, service.position, service.date, services), "")
                if choice is not None and choice["excluded"].get(shown) == why:
                    why = ""
            if why:
                problem = f"{shown}: {why[0].lower()}{why[1:]}"
        if problem:
            problems.append(f"{service.date:%d/%m/%Y}, {' '.join(p for p in (service.position, room) if p)}: {problem}")
    return problems


# ###################################################################################
# (2) ANULAR
# ###################################################################################
def undo_publication(
    session: Session, *, entity_id: int, menu_key: str, department: str, run_id: str, today: date,
    user_id: Optional[int],
) -> str:
    """Passa a inativos os registos futuros desta publicação que ninguém alterou. Não elimina nada."""
    menu_config = load_menu_config(session, entity_id=entity_id, menu_key=menu_key)
    scope = _check_access(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, menu_config=menu_config,
                          action="editar", department=department)
    keys = menu_config[AUTO_SCALE_KEY]["scale"]
    undone, past, changed = 0, 0, 0
    for row in session.scalars(select(ProcessRecord).where(
        ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == menu_key,
        ProcessRecord.state == STATE_ACTIVE,
    )):
        values = json.loads(row.values_json or "{}")
        origin = json.loads(values.get(ORIGIN_KEY) or "{}")
        if origin.get("run") != run_id:
            continue
        if origin["mark"] != _mark(values, keys) or (scope == "proprio" and row.created_by_user_id != user_id):
            changed += 1
        elif date.fromisoformat(values[keys["date"]][:10]) <= today:
            past += 1
        else:
            row.state, row.updated_at = STATE_INACTIVE, datetime.now(timezone.utc)
            undone += 1
    if not undone:
        raise ScaleConfigError("Esta publicação já não tem registos futuros por alterar. Nada mudou.")
    session.flush()
    parts = [_count(undone, "registo passou a inativo", "registos passaram a inativos")]
    if past:
        parts.append(_count(past, "ficou por ser de hoje ou de data passada", "ficaram por serem de hoje ou de datas passadas"))
    if changed:
        parts.append(_count(changed, "ficou por ter sido alterado à mão", "ficaram por terem sido alterados à mão"))
    return ", ".join(parts)


__all__ = ["publish_draft", "undo_publication"]
