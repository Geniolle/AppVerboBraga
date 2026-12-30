from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from appgenesis.services.process_settings.list_service import get_process_list_options_v1
from appgenesis.services.process_settings.normalizers import _load_menu_config

SYSTEM_PROFILE_MENU_KEY = "administrativo"
SYSTEM_PROFILE_LIST_KEY = "list_perfis_no_sistema"


def load_system_profile_config_v1(session: Session | None) -> dict[str, Any]:
    # Configuracao do menu Administrativo (onde vive a lista Perfis no sistema). Sem sessao, vazio.
    if session is None:
        return {}
    return _load_menu_config(session, SYSTEM_PROFILE_MENU_KEY)


def load_system_profile_options_v1(session: Session | None) -> list[tuple[str, str]]:
    # Opcoes (valor interno, rotulo) da lista Perfis no sistema. Chaves fixas, rotulos da lista.
    return get_process_list_options_v1(load_system_profile_config_v1(session), SYSTEM_PROFILE_LIST_KEY)


def system_profile_labels_v1(options: list[tuple[str, str]]) -> dict[str, str]:
    return {value: label for value, label in options}
