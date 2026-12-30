from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from appgenesis.services.process_settings.list_service import get_process_list_options_v1
from appgenesis.services.process_settings.normalizers import _load_menu_config

SYSTEM_PROFILE_MENU_KEY = "administrativo"
SYSTEM_PROFILE_LIST_KEY = "list_perfis_no_sistema"
SYSTEM_PROFILE_LIST_LABEL = "Perfis no sistema"
# Semente inicial (mesma lista de antes). Chave interna fixa; rotulo editavel na lista.
SYSTEM_PROFILE_SEED_ITEMS: tuple[tuple[str, str], ...] = (
    ("User", "default"),
    ("Admin", "owner"),
    ("Super User", "super_user"),
    ("Legado", "legado"),
)


def ensure_system_profile_list_v1(menu_config: dict[str, Any]) -> dict[str, Any]:
    # Acrescenta a lista Perfis no sistema se faltar. Nao mexe em listas existentes.
    result = dict(menu_config or {})
    lists = result.get("process_lists")
    lists = list(lists) if isinstance(lists, list) else []
    if any(isinstance(item, dict) and item.get("key") == SYSTEM_PROFILE_LIST_KEY for item in lists):
        result["process_lists"] = lists
        return result
    lists.append(
        {
            "key": SYSTEM_PROFILE_LIST_KEY,
            "label": SYSTEM_PROFILE_LIST_LABEL,
            "field_type": "manual",
            "status": "ativo",
            "items": [label for label, _value in SYSTEM_PROFILE_SEED_ITEMS],
            "item_values": {label: value for label, value in SYSTEM_PROFILE_SEED_ITEMS},
        }
    )
    result["process_lists"] = lists
    return result


def load_system_profile_config_v1(session: Session | None) -> dict[str, Any]:
    # Configuracao do menu Administrativo (onde vive a lista Perfis no sistema). Sem sessao, vazio.
    if session is None:
        return {}
    # Sem lista gravada, usa a semente (mesma lista inicial). Lista gravada passa a ter prioridade.
    return ensure_system_profile_list_v1(_load_menu_config(session, SYSTEM_PROFILE_MENU_KEY))


def load_system_profile_options_v1(session: Session | None) -> list[tuple[str, str]]:
    # Opcoes (valor interno, rotulo) da lista Perfis no sistema. Chaves fixas, rotulos da lista.
    return get_process_list_options_v1(load_system_profile_config_v1(session), SYSTEM_PROFILE_LIST_KEY)


def system_profile_labels_v1(options: list[tuple[str, str]]) -> dict[str, str]:
    return {value: label for value, label in options}
