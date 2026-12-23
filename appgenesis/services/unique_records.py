"""Registos sem duplicados.

Os campos que não podem repetir vivem na configuração do menu
(menu_config["unique_fields"]); sem campos não há verificação. Só contam registos ativos.
A vaga única (menu_config["single_slot_fields"]) limita a um registo por combinação e só vale
nos registos que têm todos os campos dela visíveis e preenchidos.
docs/specs/registos-sem-duplicados-v1.md
"""

from __future__ import annotations

import json
from typing import Any, Iterable

from sqlalchemy import func, select

from appgenesis.models import SidebarMenuSetting
from appgenesis.services.profile import _normalize_process_rule_lookup_text

UNIQUE_FIELDS_KEY = "unique_fields"
SINGLE_SLOT_FIELDS_KEY = "single_slot_fields"


# ###################################################################################
# (1) REGRA
# ###################################################################################
def normalize_unique_fields_v1(raw: Any) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        return []
    return list(dict.fromkeys(key for key in (str(item or "").strip().lower() for item in raw) if key))


def unique_signature_v1(field_keys: list[str], values: dict[str, Any]) -> tuple[str, ...]:
    """Valores dos campos da regra, sem diferença de maiúsculas/acentos."""
    return tuple(_normalize_process_rule_lookup_text(values.get(key)) for key in field_keys)


def has_duplicate_v1(
    field_keys: list[str], values: dict[str, Any], records: Iterable[dict[str, Any]], record_id: str = ""
) -> bool:
    signature = unique_signature_v1(field_keys, values)
    if not any(signature):
        return False
    return any(
        str(record.get("record_id") or "") != record_id
        and str(record.get("state") or "").strip().lower() != "inativo"
        and unique_signature_v1(field_keys, record.get("values") or {}) == signature
        for record in records
    )


def is_slot_taken_v1(
    field_keys: list[str],
    values: dict[str, Any],
    records: Iterable[dict[str, Any]],
    record_id: str = "",
    hidden_keys: Iterable[str] = (),
) -> bool:
    """Vaga já ocupada por outro registo ativo; sem todos os campos visíveis e preenchidos não há vaga."""
    if set(hidden_keys).intersection(field_keys) or not all(unique_signature_v1(field_keys, values)):
        return False
    return has_duplicate_v1(field_keys, values, records, record_id)


# ###################################################################################
# (2) GRAVAR A REGRA (Definições)
# ###################################################################################
def update_sidebar_menu_unique_fields_v1(
    session: Any, menu_key: str, raw_fields: Any, raw_slot_fields: Any = ()
) -> tuple[bool, str]:
    """Grava ou remove (nenhum campo) as regras de duplicados e de vaga única do menu."""
    clean_menu_key = str(menu_key or "").strip().lower()
    row = session.execute(
        select(SidebarMenuSetting).where(func.lower(func.trim(SidebarMenuSetting.menu_key)) == clean_menu_key)
    ).scalar_one_or_none()
    if row is None:
        return False, "Menu não encontrado."
    try:
        menu_config = json.loads(row.menu_config or "{}")
    except json.JSONDecodeError:
        return False, "A configuração do menu está inválida."

    rules = {
        UNIQUE_FIELDS_KEY: normalize_unique_fields_v1(raw_fields),
        SINGLE_SLOT_FIELDS_KEY: normalize_unique_fields_v1(raw_slot_fields),
    }
    known = {
        str(field.get("key") or "").strip().lower()
        for field in menu_config.get("additional_fields") or []
        if isinstance(field, dict)
    }
    if any(key not in known for field_keys in rules.values() for key in field_keys):
        return False, "Escolha campos deste processo."
    for rule_key, field_keys in rules.items():
        if field_keys:
            menu_config[rule_key] = field_keys
        else:
            menu_config.pop(rule_key, None)

    row.menu_config = json.dumps(menu_config, ensure_ascii=False)
    session.commit()
    return True, ""
