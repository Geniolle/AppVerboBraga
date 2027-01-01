"""Instala o modulo Cantina: modulo, seccao e menus. So estrutura, sem dados.

Idempotente: so cria o que falta. Um nome, ordem, icone ou seccao mudado em Definicoes mantem-se.
Nao da acesso a ninguem: isso faz-se nas funcoes e perfis de autorizacao.

    python scripts/modules/setup_canteen.py                  instala
    python scripts/modules/setup_canteen.py --activate 1001  instala e ativa na entidade Nº 1001
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from appgenesis.models import AppModule, CanteenList, Entity, EntityModuleEntitlement, SidebarMenuItem, SidebarMenuSetting  # noqa: E402
from appgenesis.modules.menus import CANTEEN_MODULE_KEY, MODULE_MENUS  # noqa: E402
from appgenesis.services.process_settings.normalizers import (  # noqa: E402
    MENU_CONFIG_DISPLAY_ORDER_KEY,
    MENU_CONFIG_SIDEBAR_SECTION_KEY,
    MENU_CONFIG_SIDEBAR_SECTIONS_KEY,
    MENU_VISIBILITY_SCOPES,
    _normalize_menu_display_order,
    _parse_menu_config,
    active_owner_entity_id_v1,
    ensure_sidebar_menu_settings_defaults,
    menu_row_entity_id_v1,
    normalize_sidebar_sections,
)

SECTION_KEY = "cantina"
SECTION_LABEL = "Cantina"
# Chave do menu, nome inicial e icone (sidebar_icon_catalog).
MENUS = (
    ("cantina_pos", "Ponto de venda", "shopping_cart"),
    ("cantina_catalogo", "Catálogo", "book-open"),
    ("cantina_compras", "Compras e stock", "package"),
    ("cantina_caixa", "Caixa", "wallet"),
    ("cantina_relatorios", "Relatórios", "chart-bar"),
)

# Motivos de oferta com que uma entidade comeca. Mudam-se no Catalogo.
GIFT_REASONS = ("Ação social", "Equipa de serviço", "Visitante")


# ###################################################################################
# (1) MODULO
# ###################################################################################
def _install_module(session: Session) -> None:
    if session.scalar(select(AppModule).where(AppModule.module_key == CANTEEN_MODULE_KEY)) is None:
        session.add(AppModule(
            module_key=CANTEEN_MODULE_KEY, module_name=SECTION_LABEL, menu_group=SECTION_KEY, is_core=False,
            is_active=True, display_order=310,
            description="Ponto de venda, catálogo, compras, stock, caixa e relatórios da cantina.",
        ))
        session.flush()
    for order, (menu_key, label, icon) in enumerate(MENUS):
        # O Adam le daqui o modulo de cada menu.
        if session.scalar(select(SidebarMenuItem).where(SidebarMenuItem.item_key == menu_key)) is None:
            session.add(SidebarMenuItem(
                module_key=CANTEEN_MODULE_KEY, group_key=SECTION_KEY, item_key=menu_key, label=label, icon=icon,
                route_path=MODULE_MENUS[menu_key].route, display_order=310 + order, requires_admin=False, is_active=True,
            ))


# ###################################################################################
# (2) SECCAO E MENUS (da entidade Owner, para todas as entidades)
# ###################################################################################
def _install_section(session: Session) -> None:
    row = session.scalar(select(SidebarMenuSetting).where(
        SidebarMenuSetting.menu_key == "administrativo",
        SidebarMenuSetting.entity_id == menu_row_entity_id_v1(session, "administrativo"),
    ))
    config = _parse_menu_config(row.menu_config)
    sections = normalize_sidebar_sections(config.get(MENU_CONFIG_SIDEBAR_SECTIONS_KEY))
    if any(section["key"] == SECTION_KEY for section in sections):
        return
    config[MENU_CONFIG_SIDEBAR_SECTIONS_KEY] = normalize_sidebar_sections([
        *sections,
        {"key": SECTION_KEY, "label": SECTION_LABEL, "visibility_scopes": list(MENU_VISIBILITY_SCOPES)},
    ])
    row.menu_config = json.dumps(config, ensure_ascii=False)


def _install_menus(session: Session, owner_entity_id: int) -> list[str]:
    rows = session.scalars(select(SidebarMenuSetting)).all()
    existing = {row.menu_key for row in rows}
    last_order = max(
        (_normalize_menu_display_order(_parse_menu_config(row.menu_config).get(MENU_CONFIG_DISPLAY_ORDER_KEY)) or 0
         for row in rows),
        default=0,
    )
    created = []
    for menu_key, label, icon in MENUS:
        if menu_key in existing:
            continue
        last_order += 1
        session.add(SidebarMenuSetting(
            entity_id=owner_entity_id, menu_key=menu_key, menu_label=label, is_active=True, is_deleted=False,
            menu_config=json.dumps({
                "requires_admin": True,
                "visibility_scopes": list(MENU_VISIBILITY_SCOPES),
                MENU_CONFIG_SIDEBAR_SECTION_KEY: SECTION_KEY,
                MENU_CONFIG_DISPLAY_ORDER_KEY: last_order,
                "sidebar_icon": icon,
                "additional_fields": [],
                "visible_fields": [],
                "visible_field_headers": {},
            }, ensure_ascii=False),
        ))
        created.append(menu_key)
    return created


# ###################################################################################
# (3) ATIVAR NUMA ENTIDADE
# ###################################################################################
def activate(session: Session, entity_number: int) -> None:
    entity_id = session.scalar(select(Entity.id).where(Entity.entity_number == entity_number))
    if entity_id is None:
        raise SystemExit(f"Não existe a entidade Nº {entity_number}.")
    entitlement = session.scalar(select(EntityModuleEntitlement).where(
        EntityModuleEntitlement.entity_id == entity_id, EntityModuleEntitlement.module_key == CANTEEN_MODULE_KEY,
    ))
    if entitlement is None:
        entitlement = EntityModuleEntitlement(entity_id=entity_id, module_key=CANTEEN_MODULE_KEY)
        session.add(entitlement)
    if entitlement.status != "active":
        entitlement.status = "active"
        entitlement.starts_at = datetime.now(timezone.utc)
        entitlement.expires_at = None
    if session.scalar(select(CanteenList.id).where(
        CanteenList.entity_id == entity_id, CanteenList.kind == "gift_reason").limit(1)) is None:
        session.add_all([CanteenList(entity_id=entity_id, kind="gift_reason", name=name) for name in GIFT_REASONS])


def install(session: Session) -> list[str]:
    """Devolve as chaves dos menus criados agora."""
    ensure_sidebar_menu_settings_defaults(session)
    owner_entity_id = active_owner_entity_id_v1(session)
    if owner_entity_id is None:
        raise SystemExit("Não há entidade Owner ativa para guardar os menus.")
    _install_module(session)
    _install_section(session)
    return _install_menus(session, owner_entity_id)


def main() -> None:
    from appgenesis.db.session import SessionLocal

    parser = argparse.ArgumentParser(description="Instala o módulo Cantina.")
    parser.add_argument("--activate", type=int, action="append", default=[], metavar="Nº", help="Nº da entidade")
    arguments = parser.parse_args()
    with SessionLocal() as session:
        created = install(session)
        for entity_number in arguments.activate:
            activate(session, entity_number)
        session.commit()
    print("Menus criados:", ", ".join(created) or "nenhum (já existiam)")
    print("Ativo agora nas entidades:", ", ".join(map(str, arguments.activate)) or "nenhuma indicada")


if __name__ == "__main__":
    main()
