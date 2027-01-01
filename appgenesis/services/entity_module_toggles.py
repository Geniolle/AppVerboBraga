from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.domains.modules.repositories import find_entity_module_entitlement
from appgenesis.models.modules import AppModule, EntityModuleEntitlement
from appgenesis.modules.bookstore.buyers import leave_store
from appgenesis.modules.bookstore.cash import current_cash
from appgenesis.modules.bookstore.catalog import lock_entity
from appgenesis.modules.canteen.cash import current_cash as current_canteen_cash
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY, CANTEEN_MODULE_KEY, SUPPLIES_MODULE_KEY
from appgenesis.modules.supplies.defaults import seed_defaults
from appgenesis.services.owner_scope import owner_entity_id_v1

STATUS_ACTIVE_V1 = "active"
STATUS_INACTIVE_V1 = "inactive"


class ModuleToggleError(ValueError):
    """O processo nao pode mudar agora. A mensagem mostra-se a quem gravou."""


# ###################################################################################
# (1) MODULOS CONFIGURAVEIS (app_modules, nao core, ativos)
# ###################################################################################

def _modulos_configuraveis_v1(session: Session) -> list[AppModule]:
    return list(
        session.scalars(
            select(AppModule)
            .where(AppModule.is_core.is_(False), AppModule.is_active.is_(True))
            .order_by(AppModule.module_name, AppModule.module_key)
        )
    )


def list_configurable_modules_v1(session: Session) -> list[tuple[str, str]]:
    """Lista do campo Módulo dos perfis de autorização: todos os processos adicionais, A-Z."""
    return [(modulo.module_key, modulo.module_name) for modulo in _modulos_configuraveis_v1(session)]


def module_active_v1(session: Session, entity_id: int | None, module_key: str | None) -> bool:
    """Perfil sem módulo: sempre visível. Com módulo: só se a entidade o tem ativo."""
    clean_key = str(module_key or "").strip().lower()
    if not clean_key:
        return True
    if entity_id is None:
        return False
    return _tem_acesso_v1(session, entity_id, clean_key)


def pode_gerir_modulos_v1(session: Session, selected_entity_id: int | None, can_manage_tenant_structure: bool) -> bool:
    """Só o Owner, com a entidade 1000 como contexto ativo, liga e desliga processos adicionais."""
    if not can_manage_tenant_structure or selected_entity_id is None:
        return False
    return int(selected_entity_id) == owner_entity_id_v1(session)


# ###################################################################################
# (2) LEITURA PARA O FORMULARIO DA ENTIDADE
# ###################################################################################

def _tem_acesso_v1(session: Session, entity_id: int, module_key: str) -> bool:
    """A mesma regra dos menus e das rotas: o interruptor mostra o que a entidade tem de facto."""
    return isinstance(resolve_module_access(session, entity_id, module_key), ModuleAccessGranted)


def list_entity_module_toggles_v1(session: Session, entity_id: int) -> list[dict[str, object]]:
    return [
        {
            "module_key": modulo.module_key,
            "module_name": modulo.module_name,
            "active": _tem_acesso_v1(session, entity_id, modulo.module_key),
        }
        for modulo in _modulos_configuraveis_v1(session)
    ]


# ###################################################################################
# (3) REGRAS DAS LOJAS: uma Livraria por entidade (docs/specs/livraria-entidades-v1.md) e caixa fechada ao desligar
# ###################################################################################

LOJAS_COM_CAIXA_V1 = {
    BOOKSTORE_MODULE_KEY: ("Livraria", current_cash),
    CANTEEN_MODULE_KEY: ("Cantina", current_canteen_cash),
}


def _antes_de_ligar_v1(session: Session, entity_id: int, module_key: str) -> None:
    if module_key == BOOKSTORE_MODULE_KEY:
        leave_store(session, entity_id)
    elif module_key == SUPPLIES_MODULE_KEY:
        seed_defaults(session, entity_id)


def _antes_de_desligar_v1(session: Session, entity_id: int, module_key: str) -> None:
    loja = LOJAS_COM_CAIXA_V1.get(module_key)
    if loja is None:
        return
    nome, caixa_aberta = loja
    lock_entity(session, entity_id)
    if caixa_aberta(session, entity_id) is not None:
        raise ModuleToggleError(f"A {nome} tem a caixa aberta. Feche a caixa antes de a desativar.")


# ###################################################################################
# (4) GRAVACAO: so muda o que mudou; chaves desconhecidas sao ignoradas; nunca apaga dados
# ###################################################################################

def save_entity_module_toggles_v1(
    session: Session,
    entity_id: int,
    enabled_keys: set[str],
    user_id: int | None,
) -> None:
    for modulo in _modulos_configuraveis_v1(session):
        module_key = modulo.module_key
        quer_ativo = module_key in enabled_keys
        if quer_ativo == _tem_acesso_v1(session, entity_id, module_key):
            continue
        entitlement = find_entity_module_entitlement(session, entity_id, module_key)
        if not quer_ativo:
            _antes_de_desligar_v1(session, entity_id, module_key)
            entitlement.status = STATUS_INACTIVE_V1
            continue
        _antes_de_ligar_v1(session, entity_id, module_key)
        if entitlement is None:
            entitlement = EntityModuleEntitlement(entity_id=entity_id, module_key=module_key)
            session.add(entitlement)
        entitlement.status = STATUS_ACTIVE_V1
        entitlement.starts_at = datetime.now(timezone.utc)
        entitlement.expires_at = None
        entitlement.enabled_by_user_id = user_id
