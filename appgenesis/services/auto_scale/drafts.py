"""Rascunho da escala automática (docs/specs/escala-automatica-v1.md, secção 7).

Gerações e lugares do rascunho são registos normais, em dois menus de lista: os acessos, a Condição do
departamento e os formulários são os de qualquer menu. Aqui fica só o que é próprio da escala: gravar uma
geração calcula o rascunho, e mudar a pessoa de um lugar explica a mudança. Nunca toca na Escala publicada.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.department import Department
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.auto_scale.engine import EXCLUSIONS, Decision, ScaleResult, generate
from appgenesis.services.auto_scale.loader import KeptPlace, LoadedScale, ScaleConfigError, load_auto_scale_config, load_scale_input
from appgenesis.services.department_people import list_department_people_options
from appgenesis.services.process_records_service import (
    STATE_ACTIVE,
    STATE_INACTIVE,
    create_process_record,
    list_process_records,
)

# Nos menus das gerações e do rascunho: menu Escala onde está a ligação dos campos.
AUTO_SCALE_MENU_KEY = "auto_scale_menu"
DRAFTS_KEY = "drafts"
# Dentro dos valores do lugar, fora do formulário: a escolha original do motor.
CHOICE_KEY = "auto_scale__choice"
BY_HAND, EMPTY_BY_HAND = "Escolhido à mão.", "Deixado vazio à mão."


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _today() -> date:
    return date.today()


def _draft_config(
    session: Session, entity_id: int, menu_key: str, menu_config: Any
) -> tuple[str, dict[str, Any], str]:
    """("runs" | "items" | "", ligação dos rascunhos, menu Escala)."""
    scale_menu = menu_config.get(AUTO_SCALE_MENU_KEY) if isinstance(menu_config, dict) else None
    if not scale_menu:
        return "", {}, ""
    drafts = load_auto_scale_config(session, entity_id=entity_id, menu_key=scale_menu).get(DRAFTS_KEY) or {}
    kind = next((name for name in ("runs", "items") if (drafts.get(name) or {}).get("menu") == menu_key), "")
    if not kind:
        raise ScaleConfigError("Este menu não está ligado à escala automática.")
    return kind, drafts, str(scale_menu)


def _choice(values: dict[str, Any]) -> Optional[dict[str, Any]]:
    try:
        choice = json.loads(values.get(CHOICE_KEY) or "null")
    except json.JSONDecodeError:
        return None
    return choice if isinstance(choice, dict) else None


# ###################################################################################
# (1) AJUSTAR UM LUGAR
# ###################################################################################
def prepare_draft_values(
    session: Session, *, entity_id: int, menu_key: str, menu_config: Any, values: dict[str, Any],
    stored_values: dict[str, Any], record_id: str = "",
) -> dict[str, Any]:
    """Valores a gravar. Noutros menus devolve-os iguais. Raises ScaleConfigError."""
    kind, drafts, _ = _draft_config(session, entity_id, menu_key, menu_config)
    if kind != "items":
        return values
    keys = drafts["items"]
    choice, person = _choice(stored_values), _text(values.get(keys["person"]))
    result = {**values, keys["reason"]: BY_HAND if person else EMPTY_BY_HAND}
    if choice is not None:
        result[CHOICE_KEY] = stored_values[CHOICE_KEY]
        if person == choice["person"]:
            result[keys["reason"]] = choice["reason"]
        elif choice["excluded"].get(person):
            result[keys["reason"]] += f" Atenção: {choice['excluded'][person]}"
    if person and person != _text(stored_values.get(keys["person"])):
        _check_person(session, entity_id, keys, result, person, record_id)
    return result


def _check_person(
    session: Session, entity_id: int, keys: dict[str, str], values: dict[str, Any], person: str, record_id: str
) -> None:
    department, role = _text(values.get(keys["department"])), _text(values.get(keys["role"]))
    people = list_department_people_options(session, entity_id=entity_id, departments={department.casefold()})
    roles = {
        name for option in people if _text(option["value"]) == person
        for found in option["positions"].values() for name in found
    }
    if role not in roles:
        raise ScaleConfigError(f"{person} não tem a função {role} neste departamento.")
    place = [keys[name] for name in ("department", "person", "role", "date", "room") if keys.get(name)]
    for record in list_process_records(session, entity_id=entity_id, menu_key=keys["menu"], state=STATE_ACTIVE):
        if record["record_id"] != record_id and all(
            _text(record["values"].get(key)) == _text(values.get(key)) for key in place
        ):
            raise ScaleConfigError(f"{person} já está neste lugar e data, noutra linha do rascunho.")


# ###################################################################################
# (2) GERAR
# ###################################################################################
def _closed_dates(raw: Any) -> set[date]:
    result = set()
    for part in str(raw or "").replace(";", ",").replace("\n", ",").split(","):
        if part.strip():
            try:
                result.add(datetime.strptime(part.strip(), "%d/%m/%Y").date())
            except ValueError:
                raise ScaleConfigError(
                    f'Data sem culto "{part.strip()}": escreva dia/mês/ano, com vírgulas entre as datas.'
                ) from None
    return result


def _is_kept(values: dict[str, Any], keys: dict[str, str]) -> bool:
    """Fixado, trocado à mão ou criado à mão: gerar de novo não lhe mexe."""
    choice = _choice(values)
    return values.get(keys["locked"]) == "1" or choice is None or _text(values.get(keys["person"])) != choice["person"]


def _item_values(keys: dict[str, str], loaded: LoadedScale, decision: Decision) -> dict[str, str]:
    names, slot = loaded.names, decision.slot
    person = names.get(decision.person_id or 0, "")
    excluded = {names[key]: EXCLUSIONS[code] for key, code in decision.excluded.items()}
    values = {
        keys["department"]: loaded.department,
        keys["date"]: slot.date.isoformat(),
        keys["role"]: slot.position,
        keys["person"]: person,
        keys["locked"]: "0",
        keys["reason"]: decision.reason,
        keys["candidates"]: "\n".join(names[key] for key in decision.candidates if key != decision.person_id),
        keys["excluded"]: "\n".join(f"{name}: {why}" for name, why in excluded.items()),
        CHOICE_KEY: json.dumps(
            {"person": person, "reason": decision.reason, "intent": decision.intent,
             "turn": decision.consumes_turn, "excluded": excluded},
            ensure_ascii=False,
        ),
    }
    if keys.get("room"):
        values[keys["room"]] = slot.room
    return values


def warning_lines(loaded: LoadedScale, result: ScaleResult) -> list[str]:
    names, lines = loaded.names, []
    for kind, value in result.warnings:
        if kind == "no_people":
            lines.append(f"{value[0]}: ninguém tem esta função.")
        elif kind == "short":
            lines.append(f"{value[0]}: há mais lugares do que as pessoas cobrem.")
        elif kind == "pending":
            lines.append(f"{names[value]} não ficou com nenhuma data.")
        elif kind == "two_places":
            lines.append(f"{names[value[0]]} tem duas funções em {value[1]:%d/%m/%Y}.")
        else:
            lines.append(f"{names[value[0]]} serve em {value[1]:%d/%m/%Y} sem a pessoa a quem está ligada.")
    lines += [f"{names[person]} não indicou a disponibilidade." for person in loaded.missing_availability]
    return list(dict.fromkeys(lines))


def sync_draft(
    session: Session, *, entity_id: int, menu_key: str, menu_config: Any, record_id: str, user_id: Optional[int]
) -> str:
    """Depois de gravar uma geração (sem commit): ativa calcula o rascunho, inativa descarta-o.

    Devolve a frase a mostrar; noutros menus, vazio. Raises ScaleConfigError: quem chama desfaz tudo.
    """
    kind, drafts, scale_menu = _draft_config(session, entity_id, menu_key, menu_config)
    if kind != "runs":
        return ""
    run_keys, keys = drafts["runs"], drafts["items"]
    run = session.scalars(select(ProcessRecord).where(
        ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == menu_key,
        ProcessRecord.record_id == record_id,
    )).one()
    run_values = json.loads(run.values_json)
    wanted = _text(run_values.get(run_keys["department"])).casefold()
    # Bloqueia o departamento: duas gerações ao mesmo tempo não criam lugares a dobrar.
    department_id = next((
        row.id for row in session.scalars(
            select(Department).where(Department.entity_id == int(entity_id)).with_for_update()
        ) if _text(row.name).casefold() == wanted
    ), 0)
    rows = [
        (row, values)
        for row in session.scalars(select(ProcessRecord).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == keys["menu"],
        ))
        for values in [json.loads(row.values_json or "{}")]
        if _text(values.get(keys["department"])).casefold() == wanted
    ]
    if run.state != STATE_ACTIVE:
        for row, _ in rows:
            row.state = STATE_INACTIVE
        session.flush()
        return "Rascunho descartado."

    try:
        start = max(date.fromisoformat(_text(run_values.get(run_keys["start"]))[:10]), _today())
    except ValueError:
        raise ScaleConfigError("Indique a data de início.") from None
    closed = _closed_dates(run_values.get(run_keys["closed"]))
    kept = {
        row.id: values for row, values in rows
        if row.state == STATE_ACTIVE and _is_kept(values, keys)
        and date.fromisoformat(values[keys["date"]]) not in closed
    }
    loaded = load_scale_input(
        session, entity_id=entity_id, menu_key=scale_menu, department_id=department_id, start=start,
        closed_dates=closed,
        kept=[
            KeptPlace(
                date.fromisoformat(values[keys["date"]]), _text(values.get(keys["role"])),
                _text(values.get(keys.get("room") or "")), _text(values.get(keys["person"])),
            ) for values in kept.values()
        ],
    )
    result = generate(loaded.data)
    for row, _ in rows:
        if row.id not in kept:
            session.delete(row)
    session.flush()
    for decision in result.decisions:
        create_process_record(
            session, entity_id=entity_id, menu_key=keys["menu"], values=_item_values(keys, loaded, decision),
            section_key=keys["section"], created_by_user_id=user_id,
        )
    places = _order_by_date(session, entity_id, keys, wanted)

    empty = sum(1 for values in places if not values.get(keys["person"]))
    head = f"{len(places)} {'lugar' if len(places) == 1 else 'lugares'}, {empty} por preencher"
    lines = [f"{head}, {len(kept)} mantidos da versão anterior." if kept else f"{head}."]
    if places:
        first, last = (date.fromisoformat(values[keys["date"]]) for values in (places[0], places[-1]))
        lines[0] = f"De {first:%d/%m/%Y} a {last:%d/%m/%Y}: {lines[0]}"
    for name, count in sorted(Counter(_text(v[keys["person"]]) for v in places if v.get(keys["person"])).items()):
        lines.append(f"{name}: {count}")
    run.values_json = json.dumps(
        {**run_values, run_keys["summary"]: "\n".join([*lines, *warning_lines(loaded, result)])}, ensure_ascii=False
    )
    session.flush()
    return f"Rascunho pronto. {lines[0]}"


def _order_by_date(session: Session, entity_id: int, keys: dict[str, str], department: str) -> list[dict[str, Any]]:
    """A lista mostra primeiro o registo mais recente: a hora de criação dá a ordem das datas."""
    rows = [
        (values.get(keys["date"]) or "", _text(values.get(keys["role"])), _text(values.get(keys.get("room") or "")),
         row.id, row, values)
        for row in session.scalars(select(ProcessRecord).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == keys["menu"],
            ProcessRecord.state == STATE_ACTIVE,
        ))
        for values in [json.loads(row.values_json or "{}")]
        if _text(values.get(keys["department"])).casefold() == department
    ]
    now = datetime.now(timezone.utc)
    for at, item in enumerate(sorted(rows, key=lambda item: item[:4])):
        item[4].created_at = now - timedelta(milliseconds=at)
    return [item[5] for item in sorted(rows, key=lambda item: item[:4])]
