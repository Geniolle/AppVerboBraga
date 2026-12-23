"""Registos sem duplicados.

Os campos que não podem repetir vivem na configuração do menu
(menu_config["unique_fields"]); sem campos não há verificação. Só contam registos ativos.
docs/specs/registos-sem-duplicados-v1.md
"""

from __future__ import annotations

import json
from typing import Any, Iterable

from sqlalchemy import func, select

from appgenesis.models import SidebarMenuSetting
from appgenesis.services.process_settings.normalizers import menu_row_entity_id_v1
from appgenesis.services.profile import _normalize_process_rule_lookup_text

UNIQUE_FIELDS_KEY = "unique_fields"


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


# ###################################################################################
# (2) GRAVAR A REGRA (Definições)
# ###################################################################################
def update_sidebar_menu_unique_fields_v1(session: Any, menu_key: str, raw_fields: Any) -> tuple[bool, str]:
    """Grava ou remove (nenhum campo) a regra de duplicados do menu."""
    clean_menu_key = str(menu_key or "").strip().lower()
    row = session.execute(
        select(SidebarMenuSetting).where(
            func.lower(func.trim(SidebarMenuSetting.menu_key)) == clean_menu_key,
            SidebarMenuSetting.entity_id == menu_row_entity_id_v1(session, clean_menu_key, local_fields=False),
        )
    ).scalar_one_or_none()
    if row is None:
        return False, "Menu não encontrado."
    try:
        menu_config = json.loads(row.menu_config or "{}")
    except json.JSONDecodeError:
        return False, "A configuração do menu está inválida."

    field_keys = normalize_unique_fields_v1(raw_fields)
    known = {
        str(field.get("key") or "").strip().lower()
        for field in menu_config.get("additional_fields") or []
        if isinstance(field, dict)
    }
    if any(key not in known for key in field_keys):
        return False, "Escolha campos deste processo."
    if field_keys:
        menu_config[UNIQUE_FIELDS_KEY] = field_keys
    else:
        menu_config.pop(UNIQUE_FIELDS_KEY, None)

    row.menu_config = json.dumps(menu_config, ensure_ascii=False)
    session.commit()
    return True, ""
