"""Abas de consulta de um processo tipo lista.

Uma aba de consulta mostra os registos de outra aba que cumprem uma condição; não grava nada
de novo. Vive em menu_config["query_tabs"]. docs/specs/abas-de-consulta-v1.md
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import func, select

from appgenesis.models import SidebarMenuSetting
from appgenesis.services.process_settings.normalizers import menu_row_entity_id_v1

QUERY_TABS_KEY = "query_tabs"


# ###################################################################################
# (1) GRAVAR UMA ABA (Definições)
# ###################################################################################
def update_sidebar_menu_query_tab_v1(session: Any, menu_key: str, raw_tab: dict[str, Any]) -> tuple[bool, str]:
    """Cria ou altera uma aba de consulta; com o nome vazio remove a aba indicada."""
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

    tab_key = str(raw_tab.get("key") or "").strip().lower()
    label = str(raw_tab.get("label") or "").strip()
    tabs = [tab for tab in menu_config.get(QUERY_TABS_KEY) or [] if isinstance(tab, dict)]
    position = next((index for index, tab in enumerate(tabs) if tab.get("key") == tab_key), None)

    if not label:
        if position is None:
            return False, "Indique o nome da aba."
        del tabs[position]
    else:
        fields = {
            str(field.get("key") or "").strip().lower(): str(field.get("field_type") or "").strip().lower()
            for field in menu_config.get("additional_fields") or []
            if isinstance(field, dict)
        }
        source = str(raw_tab.get("source_section") or "").strip().lower()
        field_key = str(raw_tab.get("field_key") or "").strip().lower()
        value = str(raw_tab.get("value") or "").strip()
        if fields.get(source) != "header":
            return False, "Escolha a aba de origem."
        if fields.get(field_key) in (None, "header", "group") or not value:
            return False, "Escolha o campo da condição e o valor."
        tab = {
            "key": tab_key if position is not None else f"consulta_{uuid.uuid4().hex[:8]}",
            "label": label,
            "source_section": source,
            "field_key": field_key,
            "value": value,
            "columns": [
                key
                for key in dict.fromkeys(str(item or "").strip().lower() for item in raw_tab.get("columns") or [])
                if fields.get(key) not in (None, "header", "group")
            ],
        }
        if position is None:
            tabs.append(tab)
        else:
            tabs[position] = tab

    if tabs:
        menu_config[QUERY_TABS_KEY] = tabs
    else:
        menu_config.pop(QUERY_TABS_KEY, None)
    row.menu_config = json.dumps(menu_config, ensure_ascii=False)
    session.commit()
    return True, ""
