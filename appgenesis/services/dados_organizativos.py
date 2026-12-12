from __future__ import annotations

from datetime import date
from typing import Any

from appgenesis.services.entity_menu_data import get_entity_menu_data, set_entity_menu_data

# Dados organizativos da entidade: guardados em entity_menu_data (menu administrativo, por entidade).
DADOS_ORGANIZATIVOS_MENU_KEY = "administrativo"
DADOS_ORGANIZATIVOS_DATA_KEY = "dados_organizativos"
DIAS_DE_CULTO_OPTIONS = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")


def normalize_dias_de_culto_v1(raw_values: Any) -> list[str]:
    # Só valores da lista permitida; mantém a ordem da semana e remove duplicados.
    submitted = {str(value or "").strip() for value in (raw_values or [])}
    return [day for day in DIAS_DE_CULTO_OPTIONS if day in submitted]


def date_allowed_by_entity_calendar_v1(work_days: Any, value: Any) -> bool:
    # Sem dias de trabalho configurados nao ha limite. Data invalida nao passa.
    days = normalize_dias_de_culto_v1(work_days)
    if not days:
        return True
    if value is None:
        return False
    parsed = value if isinstance(value, date) else None
    if parsed is None:
        try:
            parsed = date.fromisoformat(str(value).strip())
        except ValueError:
            return False
    return DIAS_DE_CULTO_OPTIONS[parsed.weekday()] in days


def get_dados_organizativos_v1(session: Any, entity_id: int) -> dict[str, Any]:
    stored = get_entity_menu_data(
        session,
        entity_id,
        DADOS_ORGANIZATIVOS_MENU_KEY,
        DADOS_ORGANIZATIVOS_DATA_KEY,
        default={},
    )
    if not isinstance(stored, dict):
        stored = {}
    return {
        "calendario_ativo": stored.get("calendario_ativo") is True,
        "dias_de_culto": normalize_dias_de_culto_v1(stored.get("dias_de_culto")),
    }


def entity_work_days_v1(session: Any, entity_id: int) -> list[str]:
    # Dias que limitam o calendario: vazio quando o calendario esta desativado.
    dados = get_dados_organizativos_v1(session, entity_id)
    return dados["dias_de_culto"] if dados["calendario_ativo"] else []


def save_dados_organizativos_v1(
    session: Any, entity_id: int, dias_de_culto: Any, calendario_ativo: bool = False
) -> None:
    set_entity_menu_data(
        session,
        entity_id,
        DADOS_ORGANIZATIVOS_MENU_KEY,
        DADOS_ORGANIZATIVOS_DATA_KEY,
        {
            "calendario_ativo": bool(calendario_ativo),
            # Calendario desativado: os dias escolhidos sao limpos.
            "dias_de_culto": normalize_dias_de_culto_v1(dias_de_culto) if calendario_ativo else [],
        },
    )
