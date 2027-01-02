"""Seed minimo para o job "browser" do CI (BD vazia).

Cria: admin owner, menu Definicoes (sessoes), config de Empresa e um processo de lista "calendario".
So estrutura (copiada da forma usada em producao), sem dados pessoais. Idempotente.
Uso: DATABASE_URL=... ADMIN_LOGIN_EMAIL=... python scripts/ci_seed_browser.py
"""

from __future__ import annotations

import json
import os

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from appgenesis.models import Member, User
from appgenesis.models.department import Department
from appgenesis.services.entity_scoped_sync import sync_entity_scoped_account
from appgenesis.services.owner_admin_function import ensure_owner_admin_function_v1
from appgenesis.services.process_settings.normalizers import (
    _resolve_sidebar_menu_settings_entity_id,
    ensure_sidebar_menu_settings_defaults,
)

VISIBILITY = {
    "requires_admin": True,
    "visibility_scopes": ["owner", "legado"],
    "visibility_scope_mode": "all",
    "visibility_scope_label": "Default",
}

# Menu de configuracao (Sessoes/Menu e editor de processos), igual a producao.
SESSOES_CONFIG = {"sidebar_section": "sistema", **VISIBILITY}

# Empresa: cabecalho "Dados da empresa" com os blocos fixos, igual a producao.
EMPRESA_CONFIG = {
    "sidebar_section": "sistema",
    "additional_fields": [
        {"key": "custom_dados_da_empresa", "label": "Dados da empresa", "field_type": "header", "is_required": False}
    ],
    "process_visible_fields": ["dados_gerais", "morada"],
    "process_visible_headers": [],
    "process_visible_field_rows": [
        {"field_key": "dados_gerais", "header_key": "custom_dados_da_empresa"},
        {"field_key": "morada", "header_key": "custom_dados_da_empresa"},
    ],
    "process_visible_field_header_map": {"dados_gerais": "custom_dados_da_empresa", "morada": "custom_dados_da_empresa"},
    "process_visible_fields_configured": True,
    "visible_fields": ["custom_dados_da_empresa", "dados_gerais", "morada"],
    "visible_field_headers": {"dados_gerais": "custom_dados_da_empresa", "morada": "custom_dados_da_empresa"},
    **VISIBILITY,
}

# Processo generico de formulario (campos com a forma do processo Ausencias de producao, sem layout de lista):
# abre no card dinamico (#dynamic-process-card) e tem editor de processo (campos, listas).
_FIELDS = [
    ("custom_data_inicio", "Data início", "date", True),
    ("custom_data_fim", "Data fim", "date", False),
    ("custom_titulo", "Título", "text", True),
    ("custom_descricao", "Descrição", "text", False),
]
CALENDARIO_CONFIG = {
    "sidebar_section": "igreja",
    "process_visible_fields_configured": True,
    "process_visible_headers": ["custom_evento"],
    "process_visible_fields": [key for key, *_ in _FIELDS] + ["custom_evento"],
    "visible_field_headers": {key: "custom_evento" for key, *_ in _FIELDS},
    "process_visible_field_header_map": {key: "custom_evento" for key, *_ in _FIELDS},
    "additional_fields": [{"key": "custom_evento", "label": "Evento", "field_type": "header", "is_required": False}]
    + [{"key": key, "label": label, "field_type": kind, "is_required": req} for key, label, kind, req in _FIELDS],
    "process_visible_field_rows": [
        {"field_key": key, "header_key": "custom_evento", "display_order": n} for n, (key, *_) in enumerate(_FIELDS, 1)
    ],
    **VISIBILITY,
}

# Processo de lista (forma do Reporte Infantil): o Adam pergunta os campos e abre a criacao preenchida.
_TAB_REPORTE = "custom_reporte_sala"
_REPORTE = [
    {"key": "custom_data", "label": "Data", "field_type": "date", "is_required": True},
    *({"key": key, "label": label, "field_type": "list", "is_required": True, "list_source_type": "manual",
       "manual_list_key": f"{key}_ci", "manual_list_items": items}
      for key, label, items in (("custom_tipo", "Tipo", ["Aula", "Justificativa"]), ("custom_sala", "Sala", ["Sala 1", "Sala 2"]))),
    {"key": "custom_quantidade", "label": "Quantidade", "field_type": "number", "is_required": True},
    {"key": "custom_responsavel", "label": "Responsável", "field_type": "nome", "is_required": True,
     "auto_fill": "utilizador_logado"},
    {"key": "custom_resumo", "label": "Resumo da aula", "field_type": "longtext", "is_required": True,
     "field_group": "custom_grupo"},
    {"key": "custom_incidente", "label": "Informar incidente", "field_type": "flag"},
]
REPORTE_CONFIG = {
    "sidebar_section": "igreja",
    "shared_records": True,
    "process_layout": "list",
    "process_list_config": {"layout": "list"},
    "process_visible_fields_configured": True,
    "process_visible_headers": [_TAB_REPORTE],
    "process_visible_fields": [item["key"] for item in _REPORTE] + [_TAB_REPORTE],
    "visible_field_headers": {item["key"]: _TAB_REPORTE for item in _REPORTE},
    "process_visible_field_header_map": {item["key"]: _TAB_REPORTE for item in _REPORTE},
    "additional_fields": [{"key": _TAB_REPORTE, "label": "Reporte sala", "field_type": "header"},
                          {"key": "custom_grupo", "label": "Aula", "field_type": "group"}, *_REPORTE],
    "process_visible_field_rows": [
        {"field_key": item["key"], "header_key": _TAB_REPORTE, "display_order": n} for n, item in enumerate(_REPORTE, 1)
    ],
    # A quantidade so aparece numa aula.
    "subsequent_fields": [{"key": "r1", "trigger_field": "custom_tipo", "field_key": "custom_quantidade",
                           "operator": "equals", "trigger_value": "Aula"}],
    **VISIBILITY,
}

MENUS = [
    ("sessoes", "Definições", SESSOES_CONFIG),
    ("empresa", "Empresa", EMPRESA_CONFIG),
    ("calendario", "Calendário", CALENDARIO_CONFIG),
    ("reporte_ci", "Reporte Infantil", REPORTE_CONFIG),
]


def _upsert_menu(session: Session, entity_id: int | None, menu_key: str, label: str, config: dict) -> None:
    current = session.execute(
        text("SELECT menu_config FROM sidebar_menu_settings WHERE menu_key = :key"), {"key": menu_key}
    ).first()
    payload = {"key": menu_key, "label": label, "config": json.dumps(config, ensure_ascii=False), "entity_id": entity_id}
    if current is None:
        session.execute(
            text(
                "INSERT INTO sidebar_menu_settings (entity_id, menu_key, menu_label, is_active, is_deleted, menu_config) "
                "VALUES (:entity_id, :key, :label, TRUE, FALSE, :config)"
            ),
            payload,
        )
    elif not (current.menu_config or "").strip():
        # Menus base criados pela app vem sem config; so preenche quando vazio.
        session.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE menu_key = :key"), payload
        )


def main() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as session:  # ensure_sidebar_menu_settings_defaults faz o seu proprio commit
        # Como em producao, o admin e owner: com o filtro por funcao ligado, nao-owner sem funcao leva 403.
        updated = session.execute(
            text("UPDATE users SET system_type = 'owner' WHERE login_email = :email"),
            {"email": os.environ["ADMIN_LOGIN_EMAIL"].strip().lower()},
        ).rowcount
        assert updated == 1, "admin do CI nao encontrado (correr bootstrap_admin.py antes)"
        # O login atual valida a senha em entity_users; bootstrap_admin cria a conta legada.
        user = session.scalar(
            select(User).where(User.login_email == os.environ["ADMIN_LOGIN_EMAIL"].strip().lower())
        )
        assert user is not None, "admin do CI nao encontrado"
        member = session.get(Member, int(user.member_id))
        assert member is not None, "membro do admin do CI nao encontrado"
        sync_entity_scoped_account(session, member, user, password_hash=user.password_hash)
        # Entidade do admin = entidade owner 1000, como em producao (o editor mostra o Nº da entidade).
        session.execute(
            text(
                "UPDATE entities SET entity_number = 1000, profile_scope = 'owner' WHERE id = ("
                " SELECT me.entity_id FROM member_entities me JOIN users u ON u.member_id = me.member_id"
                " WHERE u.login_email = :email ORDER BY me.entity_id LIMIT 1)"
                " AND NOT EXISTS (SELECT 1 FROM entities WHERE entity_number = 1000)"
            ),
            {"email": os.environ["ADMIN_LOGIN_EMAIL"].strip().lower()},
        )

        ensure_sidebar_menu_settings_defaults(session)
        owner_id = session.scalar(text("SELECT id FROM entities WHERE entity_number = 1000"))
        if not session.scalar(select(Department.id).where(Department.entity_id == owner_id, Department.is_active.is_(True))):
            session.add(Department(entity_id=owner_id, name="CI departments"))
        # A entidade de CI já tem Meus dados e não tem o menu Contactos.
        config_profile = {
            "process_quantity_fields": [{"key": "mult_dep", "read_only_source": "contactos_departamentos",
                                         "repeated_field_keys": ["dep", "cargo_ci"]}],
            "additional_fields": [{"key": "cargo_ci", "field_type": "list", "list_source_type": "manual",
                                   "manual_list_key": "funcao", "manual_list_items": ["Cargo CI"]}],
        }
        session.execute(text(
            "UPDATE sidebar_menu_settings SET menu_config = "
            "(CAST(:profile AS jsonb) || COALESCE(NULLIF(menu_config, ''), '{}')::jsonb)::text "
            "WHERE entity_id = :entity AND menu_key = 'meu_perfil'"
        ), {"entity": owner_id, "profile": json.dumps(config_profile)})
        entity_id = _resolve_sidebar_menu_settings_entity_id(session)
        for menu_key, label, config in MENUS:
            _upsert_menu(session, entity_id, menu_key, label, config)
        from appgenesis.admin_subprocesses.rotulos import (
            ALL_ROLES_LABEL_KEY, PROFILE_GROUP_KEY, load_rotulos_v1, save_rotulos_v1,
        )
        rotulos = load_rotulos_v1(session, owner_id)
        rotulos.setdefault(PROFILE_GROUP_KEY, {})[ALL_ROLES_LABEL_KEY] = "Sem restrição CI"
        save_rotulos_v1(session, owner_id, rotulos)
        session.commit()
        # Filtro por funcao sempre ligado, tambem para o Owner: o admin do CI precisa da funcao
        # "Administrador (Owner)" (todos os menus da sua entidade).
        ensure_owner_admin_function_v1(session.connection())
        session.commit()
        keys = session.execute(text("SELECT menu_key FROM sidebar_menu_settings ORDER BY menu_key")).scalars().all()
    print("menus:", ", ".join(keys))


if __name__ == "__main__":
    main()
