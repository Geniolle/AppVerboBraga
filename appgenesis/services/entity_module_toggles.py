from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.modules import AppModule, EntityModuleEntitlement

STATUS_ACTIVE_V1 = "active"
STATUS_INACTIVE_V1 = "inactive"


# ###################################################################################
# (1) MODULOS CONFIGURAVEIS (app_modules, nao core, ativos)
# ###################################################################################

def _modulos_configuraveis_v1(session: Session) -> list[AppModule]:
    return list(
        session.scalars(
            select(AppModule)
            .where(AppModule.is_core.is_(False), AppModule.is_active.is_(True))
            .order_by(AppModule.display_order, AppModule.module_key)
        )
    )


# ###################################################################################
# (2) LEITURA PARA O FORMULARIO DA ENTIDADE
# ###################################################################################

def list_entity_module_toggles_v1(session: Session, entity_id: int) -> list[dict[str, object]]:
    ativos = set(
        session.scalars(
            select(EntityModuleEntitlement.module_key).where(
                EntityModuleEntitlement.entity_id == entity_id,
                EntityModuleEntitlement.status == STATUS_ACTIVE_V1,
            )
        )
    )
    return [
        {
            "module_key": modulo.module_key,
            "module_name": modulo.module_name,
            "active": modulo.module_key in ativos,
        }
        for modulo in _modulos_configuraveis_v1(session)
    ]


# ###################################################################################
# (3) GRAVACAO: upsert de entitlements; chaves desconhecidas sao ignoradas
# ###################################################################################

def save_entity_module_toggles_v1(
    session: Session,
    entity_id: int,
    enabled_keys: set[str],
    user_id: int | None,
) -> None:
    agora = datetime.now(timezone.utc)
    for modulo in _modulos_configuraveis_v1(session):
        quer_ativo = modulo.module_key in enabled_keys
        entitlement = session.scalar(
            select(EntityModuleEntitlement).where(
                EntityModuleEntitlement.entity_id == entity_id,
                EntityModuleEntitlement.module_key == modulo.module_key,
            )
        )
        if entitlement is None:
            if not quer_ativo:
                continue
            entitlement = EntityModuleEntitlement(
                entity_id=entity_id,
                module_key=modulo.module_key,
                status=STATUS_ACTIVE_V1,
                starts_at=agora,
                enabled_by_user_id=user_id,
            )
            session.add(entitlement)
            continue
        novo_status = STATUS_ACTIVE_V1 if quer_ativo else STATUS_INACTIVE_V1
        if entitlement.status != novo_status:
            entitlement.status = novo_status
            if quer_ativo:
                entitlement.starts_at = agora
                entitlement.enabled_by_user_id = user_id
