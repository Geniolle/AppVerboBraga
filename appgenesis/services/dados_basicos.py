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
    """Marca a funcao "Dados Basicos" da entidade Owner como automatica (base). Idempotente.

    Se a funcao ja existe (criada pelo Owner), mantem os seus perfis e so a torna automatica.
    Se nao existe, cria-a com o perfil Meus dados Default (exibir/editar).
    """
    owner_id = owner_entity_id_v1(session)
    if owner_id is None:
        raise ValueError("Entidade Owner (1000) nao existe.")
    owner_context = {"selected_entity_id": owner_id, "entity_number": str(OWNER_ENTITY_NUMBER_V1)}
    menu_config, items = _load_functions(session, {"entity_id": owner_id})

    existing = next(
        (i for i in items if str(i.get("label") or "").strip() == BASE_FUNCTION_LABEL_V1 or i.get("base")),
        None,
    )
    if existing is not None:
        existing.update({"base": True, "system_profile": "default", "visibility_scope_mode": "all", "status": "ativo"})
        profile_key = ""
        function_key = str(existing.get("key") or "")
        existing_profiles = list(existing.get("authorization_profiles") or [])
    else:
        profiles = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG)
        # Reutiliza um perfil ativo Default de Meus dados; a app so aceita um perfil ativo por menu/cabecalho.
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
        function_key = BASE_FUNCTION_KEY_V1
        existing_profiles = [profile_key]
        items.append({
            "key": function_key,
            "label": BASE_FUNCTION_LABEL_V1,
            "system_profile": "default",
            "visibility_scope_mode": "all",
            "status": "ativo",
            "entity_number": str(OWNER_ENTITY_NUMBER_V1),
            "authorization_profiles": existing_profiles,
            "base": True,
            "user_ids": [],
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        })
    if existing is not None:
        existing["authorization_profiles"] = existing_profiles
    if not _store_functions(session, {"entity_id": owner_id}, menu_config, items):
        raise ValueError("Menu Administrativo do Owner nao encontrado.")
    return {"function_key": function_key, "profile_key": profile_key or "(existente)"}
