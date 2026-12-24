"""Gravar a Escala à mão: a mesma pessoa em mais do que um lugar no mesmo dia (docs/specs/escala-automatica-v1.md, 4.3).

Vale o campo "Acumula no mesmo dia?" de cada função, em Definições > Departamentos. Sem a ligação
menu_config["auto_scale"]["sharing"] não há verificação.
"""

from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy.orm import Session

from appgenesis.services.auto_scale.loader import (
    AUTO_SCALE_KEY,
    SHARES_ANY,
    SHARES_NONE,
    ScaleConfigError,
    _date,
    _sharing,
    _text,
)


def sharing_conflict_v1(
    session: Session, *, entity_id: int, menu_config: Any, values: dict[str, Any], stored_values: dict[str, Any],
    records: Iterable[dict[str, Any]], record_id: str = "",
) -> str:
    """Porque é que a pessoa não pode ficar neste lugar, ou "" se puder. records: os registos ativos do menu.

    stored_values: o registo ativo antes de gravar. Sem mudar a pessoa, a data ou a função, não se volta a verificar.
    """
    config = menu_config.get(AUTO_SCALE_KEY) if isinstance(menu_config, dict) else None
    if not isinstance(config, dict) or not config.get("sharing") or not config.get("scale"):
        return ""
    keys = config["scale"]

    def _place(row: dict[str, Any]) -> tuple[str, Any, str, str]:
        return (
            _text(row.get(keys["person"])).casefold(), _date(row.get(keys["date"])),
            _text(row.get(keys["department"])).casefold(), _text(row.get(keys["role"])),
        )

    person, day, department, role = mine = _place(values)
    if not person or day is None or (stored_values and _place(stored_values) == mine):
        return ""
    others = [
        record.get("values") or {} for record in records
        if str(record.get("record_id") or "") != record_id and _place(record.get("values") or {})[:2] == (person, day)
    ]
    if not others:
        return ""
    try:
        levels = _sharing(session, entity_id, config)
    except ScaleConfigError as exc:
        return str(exc)
    for other in others:
        _, _, other_department, other_role = _place(other)
        # As duas têm de o permitir; noutro departamento, só "Pode acumular". Por marcar não acumula.
        pair = {levels.get((department, role), SHARES_NONE), levels.get((other_department, other_role), SHARES_NONE)}
        if SHARES_NONE not in pair and (department == other_department or pair == {SHARES_ANY}):
            continue
        place = " · ".join(filter(None, (
            _text(other.get(keys["department"])), other_role, _text(other.get(keys.get("room") or "")),
        )))
        return (
            f"{_text(values.get(keys['person']))} já está na escala de {day:%d/%m} em {place}, "
            "e estas funções não se acumulam no mesmo dia."
        )
    return ""


__all__ = ["sharing_conflict_v1"]
