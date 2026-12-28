"""Simular: quem pode ocupar o lugar de uma escala recusada, para o líder escolher (docs/specs/escala-simular-v1.md).

Só aparece no registo recusado (resposta preenchida e diferente da que confirma) e só para o líder do departamento.
Quem aparece já passou a avaliação da escala (_can_serve: função, ausência, outro departamento, descanso, quota).
Ordem: quem tem menos escalas no mês. Quem fica de fora não se mostra. Nada aqui grava: o líder escolhe e grava
pelo fluxo normal do registo, que valida de novo.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.auto_scale.engine import month_of
from appgenesis.services.auto_scale.loader import AUTO_SCALE_KEY, ScaleConfigError, load_menu_config, load_scale_input
from appgenesis.services.equipa_view import load_led_memberships
from appgenesis.services.scale_absences import waiting_place_ids
from appgenesis.services.own_records_view import _text, own_records_config
from appgenesis.services.process_records_service import STATE_ACTIVE
from appgenesis.services.scale_swaps import _can_serve, _is_open


def _view_configs(menu_settings: Any) -> dict[str, dict[str, Any]]:
    """Menu de origem -> configuração da vista que lê esse menu (só vistas com resposta de confirmação)."""
    result: dict[str, dict[str, Any]] = {}
    for item in menu_settings or []:
        config = own_records_config((item or {}).get("menu_config"))
        if config and config.get("confirmed") and config.get("menu"):
            result[str(config["menu"]).strip().lower()] = config
    return result


def _refused(values: dict[str, Any], config: dict[str, Any]) -> bool:
    answer = _text(values.get(config["answer"]))
    return bool(answer) and answer != _text(config["confirmed"])


def _needs_place(values: dict[str, Any], config: dict[str, Any], record_id: str, waiting: set[str]) -> bool:
    """Lugar que precisa de quem o ocupe: recusado, pedido de troca em aberto ou ausência em aberto."""
    return _refused(values, config) or _is_open(config, values) or record_id in waiting


def _led_department_id(led: dict[int, str], department: str) -> Optional[int]:
    return next((key for key, name in led.items() if _text(name).casefold() == department.casefold()), None)


def mark_refused_simulate(
    session: Session, *, entity_id: Optional[int], user_id: Optional[int], history_map: dict[str, list[dict[str, Any]]],
    menu_settings: Any,
) -> None:
    """Registo recusado de um departamento que o líder lidera ganha o campo da pessoa, para o botão Simular."""
    if entity_id is None or user_id is None or not history_map:
        return
    _, led, _ = load_led_memberships(session, entity_id=entity_id, user_id=user_id)
    if not led:
        return
    waiting = waiting_place_ids(session, entity_id=entity_id, menu_settings=menu_settings)
    for menu_key, config in _view_configs(menu_settings).items():
        for row in history_map.get(menu_key) or []:
            values = row.get("values") or {}
            if _needs_place(values, config, str(row.get("record_id") or ""), waiting) and _led_department_id(led, _text(values.get(config["department"]))) is not None:
                row["simulate"] = {"person_key": config["person"]}


def simulate_candidates(
    session: Session, *, entity_id: int, user_id: int, menu_settings: Any, menu_key: str, record_id: str
) -> list[str]:
    """Nomes que podem ocupar o lugar recusado, do menos escalado ao mais escalado no mês. Raises ValueError."""
    config = _view_configs(menu_settings).get(str(menu_key or "").strip().lower())
    if config is None:
        raise ValueError("Simular não está disponível neste processo.")
    row = session.scalars(
        select(ProcessRecord).where(
            ProcessRecord.entity_id == int(entity_id), ProcessRecord.menu_key == config["menu"],
            ProcessRecord.record_id == str(record_id), ProcessRecord.state == STATE_ACTIVE,
        )
    ).first()
    if row is None:
        raise ValueError("Registo não encontrado.")
    values = json.loads(row.values_json or "{}")
    waiting = waiting_place_ids(session, entity_id=entity_id, menu_settings=menu_settings)
    if not _needs_place(values, config, str(record_id), waiting):
        raise ValueError("Só se simula uma escala recusada ou com pedido de troca.")
    _, led, _ = load_led_memberships(session, entity_id=entity_id, user_id=user_id)
    department_id = _led_department_id(led, _text(values.get(config["department"])))
    if department_id is None:
        raise ValueError("Só o líder do departamento pode simular.")
    try:
        data = load_scale_input(
            session, entity_id=entity_id, menu_key=config["menu"], department_id=department_id, start=date.today(),
            require_needs=False,
        ).data
    except ScaleConfigError:
        return []
    role = _text(values.get(load_menu_config(session, entity_id=entity_id, menu_key=config["menu"])[AUTO_SCALE_KEY]["scale"]["role"]))
    when = date.fromisoformat(_text(values.get(config["date"]))[:10])
    month = month_of(when)
    monthly = Counter(p.person_id for p in data.published if p.person_id is not None and month_of(p.date) == month)
    people = [p for p in data.people if role in p.positions and _can_serve(data, p, role, when)]
    people.sort(key=lambda p: (monthly[p.id], p.name.casefold()))
    return [p.name for p in people]


__all__ = ["mark_refused_simulate", "simulate_candidates"]
