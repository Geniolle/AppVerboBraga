"""Funcao automatica "Dados Basicos" (criada pelo Owner, SISTEMA Default).

Da acesso aos dados basicos e pessoais do proprio utilizador (Meus dados). Aplica-se a todos os
utilizadores, sem atribuicao por utilizador, e e so de leitura para as entidades Legado.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_CONFIG
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
    AuthorizationProfileAdminRepository,
)
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    BASE_FUNCTION_KEY_V1,
    _load_functions,
    _store_functions,
)
from appgenesis.services.owner_scope import OWNER_ENTITY_NUMBER_V1, owner_entity_id_v1

BASE_FUNCTION_LABEL_V1 = "Dados Básicos"
BASE_PROFILE_LABEL_V1 = "Dados Básicos"


def ensure_dados_basicos_v1(session: Any) -> dict[str, str]:
    """Cria (ou atualiza) o perfil e a funcao "Dados Basicos" na entidade Owner. Idempotente."""
    owner_id = owner_entity_id_v1(session)
    if owner_id is None:
        raise ValueError("Entidade Owner (1000) nao existe.")
    owner_context = {"selected_entity_id": owner_id, "entity_number": str(OWNER_ENTITY_NUMBER_V1)}

    profiles = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG)
    # Reutiliza um perfil ativo Default (scope all) de Meus dados, se ja existir na entidade Owner;
    # a app so aceita um perfil ativo por menu/cabecalho.
    profile_key = next(
        (
            str(row.get("key"))
            for row in profiles.list_rows(session, owner_context)
            if row.get("status") == "ativo"
            and row.get("visibility_scope_mode") == "all"
            and row.get("menu_origin") == "meu_perfil"
        ),
        "",
    )
    if not profile_key:
        ok, reason, profile_key = profiles.save_row(
            session,
            {
                "label": BASE_PROFILE_LABEL_V1,
                "visibility_scope_mode": "all",
                "status": "ativo",
                "session_origin": "geral",
                "menu_origin": "meu_perfil",
                "tab_origin": "meu_perfil:todos",
                "authorization_level": "v2:exibir,editar",
                "dynamic_values": {},
            },
            context=owner_context,
        )
        if not ok:
            raise ValueError(f"Perfil Dados Básicos nao criado: {reason}")

    menu_config, items = _load_functions(session, {"entity_id": owner_id})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    item = {
        "key": BASE_FUNCTION_KEY_V1,
        "label": BASE_FUNCTION_LABEL_V1,
        "system_profile": "default",
        "visibility_scope_mode": "all",
        "status": "ativo",
        "entity_number": str(OWNER_ENTITY_NUMBER_V1),
        "authorization_profiles": [profile_key],
        "base": True,
        "user_ids": [],
        "created_at": now,
    }
    existing = next((i for i in items if str(i.get("key") or "").lower() == BASE_FUNCTION_KEY_V1), None)
    if existing is None:
        items.append(item)
    else:
        existing.update({k: v for k, v in item.items() if k != "created_at"})
    if not _store_functions(session, {"entity_id": owner_id}, menu_config, items):
        raise ValueError("Menu Administrativo do Owner nao encontrado.")
    return {"profile_key": profile_key, "function_key": BASE_FUNCTION_KEY_V1}
