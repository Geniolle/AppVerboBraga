from __future__ import annotations

from appgenesis.services.request_cache import memo

import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, text

from appgenesis.models.department import Department
from appgenesis.models.sidebar_menu_setting import SidebarMenuSetting

from appgenesis.admin_subprocesses.repositories.base import BaseAdminSubprocessRepository
from appgenesis.admin_subprocesses.rotulos import all_departments_label, all_roles_label, load_rotulos_v1
from appgenesis.services.system_profiles import load_system_profile_options_v1, system_profile_labels_v1
from appgenesis.services.user_system import (
    ALLOWED_USER_SYSTEM_TYPES,
    get_user_system_type_label_v1,
    normalize_user_system_type_v1,
)

from appgenesis.services.entity_menu_data import get_entity_menu_data, get_entity_menu_data_pair, set_entity_menu_data
from appgenesis.services.entity_module_toggles import list_configurable_modules_v1, module_active_v1
from appgenesis.services.owner_scope import owner_entity_id_v1

# Funcao automatica: aplica-se a todos os utilizadores (nao depende de atribuicao).
BASE_FUNCTION_KEY_V1 = "dados_basicos"

FUNCTIONS_MENU_CONFIG_KEY = "authorization_functions"
FUNCTIONS_MENU_KEY = "administrativo"
ALL_PROFILES_VALUE = "__all__"
FUNCTIONS_SCOPE_LABELS = {"all": "Default", "owner": "Owner", "legado": "Legado"}
FUNCTIONS_STATUS_LABELS = {"ativo": "Ativo", "inativo": "Inativo"}


def _normalize_status(raw_value: Any) -> str:
    clean_value = str(raw_value or "").strip().lower()
    if clean_value in {"inativo", "inactive", "0", "false", "off", "no", "nao"}:
        return "inativo"
    return "ativo"


def _normalize_scope_mode(raw_value: Any) -> str:
    clean_value = str(raw_value or "").strip().lower()
    return clean_value if clean_value in FUNCTIONS_SCOPE_LABELS else "all"


def build_function_key(label: Any) -> str:
    clean = str(label or "").strip().lower()
    clean = re.sub(r"[^a-z0-9]+", "_", clean).strip("_")
    return clean or "funcao"


def normalize_profile_keys(raw_value: Any) -> list[str]:
    raw_items = [raw_value] if isinstance(raw_value, str) else list(raw_value or [])
    keys: list[str] = []
    for item in raw_items:
        clean_key = str(item or "").strip().lower()
        if clean_key:
            keys.append(clean_key)
    return keys


ALLOWED_HIDDEN_RULE_OPERATORS = {"equals", "not_equals", "is_empty", "is_not_empty"}


def normalize_hidden_field_rules(raw_value: Any) -> list[dict[str, str]]:
    """Regras "ocultar campo" da funcao: processo, campo gatilho, operador, valor e campo a ocultar."""
    if isinstance(raw_value, str):
        try:
            raw_value = json.loads(raw_value or "[]")
        except ValueError:
            return []
    rules: list[dict[str, str]] = []
    for item in raw_value if isinstance(raw_value, list) else []:
        if not isinstance(item, dict):
            continue
        operator = str(item.get("operator") or "equals").strip().lower()
        if operator not in ALLOWED_HIDDEN_RULE_OPERATORS:
            operator = "equals"
        rule = {
            "menu_key": str(item.get("menu_key") or "").strip().lower(),
            "trigger_field_key": str(item.get("trigger_field_key") or "").strip().lower(),
            "operator": operator,
            "trigger_value": "" if operator in {"is_empty", "is_not_empty"} else str(item.get("trigger_value") or "").strip(),
            "field_key": str(item.get("field_key") or "").strip().lower(),
        }
        if rule["menu_key"] and rule["trigger_field_key"] and rule["field_key"]:
            rules.append(rule)
    return rules


def build_hidden_rules_source_v1(menu_rows: Any) -> str:
    """JSON do editor de Campos ocultos: processos e os seus campos (sem cabecalhos nem grupos)."""
    menus: list[dict[str, Any]] = []
    for row in menu_rows or []:
        if not isinstance(row, dict):
            continue
        menu_key = str(row.get("key") or "").strip().lower()
        fields = [
            {"key": str(field.get("key") or "").strip().lower(), "label": str(field.get("label") or field.get("key") or "")}
            for field in (row.get("process_additional_fields") or row.get("additional_fields") or [])
            if isinstance(field, dict)
            and str(field.get("key") or "").strip()
            and str(field.get("field_type") or "").strip().lower() not in {"header", "group"}
        ]
        if menu_key and fields:
            menus.append({"key": menu_key, "label": str(row.get("label") or row.get("menu_label") or menu_key), "fields": fields})
    return json.dumps(menus, ensure_ascii=False)


def normalize_user_ids(raw_value: Any) -> list[int]:
    ids: set[int] = set()
    for item in list(raw_value or []) if not isinstance(raw_value, (str, int)) else [raw_value]:
        try:
            ids.add(int(item))
        except (TypeError, ValueError):
            continue
    return sorted(ids)


def list_active_profile_options(
    session: Any,
    auth_config: Any,
    *,
    user_id: Any,
    entity_number: str,
) -> list[tuple[str, str]]:
    # Opcoes do campo Perfil de autorizacao: so perfis ativos da aba Perfil de autorizacao.
    from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
        AuthorizationProfileAdminRepository,
    )

    rows = AuthorizationProfileAdminRepository(auth_config).list_rows(
        session,
        context={"user_id": user_id, "entity_number": entity_number},
    )
    return [
        (str(row.get("key") or ""), str(row.get("label") or ""))
        for row in rows
        if row.get("key") and str(row.get("status") or "") == "ativo"
    ]


def _entity_id_from_context(context: dict[str, Any] | None) -> int | None:
    raw_value = (context or {}).get("entity_id")
    try:
        return int(raw_value) if raw_value not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ###################################################################################
# (1) Destinatários do perfil na entidade
# ###################################################################################
ORGANIZATION_FIELDS = ("department_id", "role_id")
ALL_ROLES_VALUE = "__all_roles__"
ALL_DEPARTMENTS_VALUE = "__all_departments__"


def _role_options(session: Any, entity_id: int) -> dict[str, str]:
    return {key: label for key, (_, label) in active_role_values(session, entity_id).items()}


def active_role_values(session: Any, entity_id: int) -> dict[str, tuple[str, str]]:
    from appgenesis.services.contactos_view import CONTACTOS_VIEW_MENU_KEY, MEU_PERFIL_MENU_KEY
    from appgenesis.services.process_settings.normalizers import _parse_menu_config
    from appgenesis.services.process_settings.role_choices import role_values

    # Contactos define o vínculo. Sem esse menu, usar Meus dados da própria entidade.
    for menu in (CONTACTOS_VIEW_MENU_KEY, MEU_PERFIL_MENU_KEY):
        setting = session.scalar(select(SidebarMenuSetting).where(
            SidebarMenuSetting.entity_id == entity_id, SidebarMenuSetting.menu_key == menu
        ))
        if setting is not None:
            break
    if not setting or setting.is_deleted or not setting.is_active:
        return {}
    config = _parse_menu_config(setting.menu_config)
    return role_values(menu, config, entity_id)


@memo("organization_options")
def organization_options(session: Any, entity_id: int | None) -> dict:
    rows = session.execute(
        select(Department.id, Department.name)
        .where(Department.entity_id == entity_id, Department.is_active.is_(True))
        .order_by(Department.name)
    ) if entity_id else []
    roles = _role_options(session, entity_id) if entity_id else {}
    rotulos = load_rotulos_v1(session, entity_id) if entity_id else {}
    label = all_roles_label(rotulos) if entity_id else ""
    if label:
        roles[ALL_ROLES_VALUE] = label
    department_label = all_departments_label(rotulos) if entity_id else ""
    department_rows = [(ALL_DEPARTMENTS_VALUE, department_label)] if department_label else []
    return {
        "department_id": (("", "—"), *department_rows, *((str(identifier), name) for identifier, name in rows)),
        "role_id": (("", "—"), *sorted(roles.items(), key=lambda pair: pair[1].casefold())),
    }


def _load_functions(session: Any, context: dict[str, Any] | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    # Dados por entidade (entity_menu_data): sem entidade nao ha funcoes.
    entity_id = _entity_id_from_context(context)
    if entity_id is None:
        return {}, []
    owner_id = owner_entity_id_v1(session)
    # Entidade ativa e owner na mesma consulta (uma só ida à base de dados).
    by_entity = get_entity_menu_data_pair(
        session,
        [entity_id] + ([owner_id] if owner_id is not None else []),
        FUNCTIONS_MENU_KEY,
        FUNCTIONS_MENU_CONFIG_KEY,
        [],
    )
    raw_items = by_entity.get(entity_id, [])
    items = [dict(item) for item in (raw_items or []) if isinstance(item, dict)]
    if owner_id is not None and owner_id != entity_id:
        owner_items = by_entity.get(owner_id, [])
        own_keys = {str(item.get("key") or "").strip().lower() for item in items}
        for item in owner_items or []:
            if not isinstance(item, dict) or not str(item.get("key") or "").strip():
                continue
            if _normalize_scope_mode(item.get("visibility_scope_mode")) != "all":
                continue
            if str(item.get("key") or "").strip().lower() in own_keys:
                continue
            items.append({**dict(item), "inherited": True})
    return {}, items


def functions_using_department_v1(session: Any, context: dict[str, Any] | None, department_id: int) -> list[str]:
    """Nomes das funções da entidade ativa que usam o departamento (P9: não pode ficar referência órfã)."""
    wanted = str(int(department_id))
    _, rows = _load_functions(session, context)
    return [
        str(row.get("label") or row.get("key") or "").strip()
        for row in rows
        if not row.get("inherited") and str(row.get("department_id") or "").strip() == wanted
    ]


def _store_functions(
    session: Any,
    context: dict[str, Any] | None,
    menu_config: dict[str, Any],
    items: list[dict[str, Any]],
) -> bool:
    entity_id = _entity_id_from_context(context)
    if entity_id is None:
        return False
    # Funcoes so existem com o menu Administrativo (linha compartilhada) no BD.
    menu_exists = session.execute(
        text("SELECT 1 FROM sidebar_menu_settings WHERE lower(trim(menu_key)) = 'administrativo' LIMIT 1")
    ).fetchone()
    if menu_exists is None:
        return False
    own_items = [item for item in items if not item.get("inherited")]
    set_entity_menu_data(
        session, entity_id, FUNCTIONS_MENU_KEY, FUNCTIONS_MENU_CONFIG_KEY, own_items
    )
    return True


def _add_organization_labels_v1(session: Any, context: dict[str, Any] | None, rows: list[dict[str, Any]]) -> None:
    # Nomes de Departamento e Cargo para a lista (so consulta a BD se alguma funcao tiver valor).
    for row in rows:
        row["department_label"] = "—"
        row["role_label"] = "—"
    entity_id = _entity_id_from_context(context)
    if entity_id is None or not any(row.get("department_id") or row.get("role_id") for row in rows):
        return
    options = organization_options(session, entity_id)
    department_names = dict(options["department_id"])
    role_names = dict(options["role_id"])
    for row in rows:
        row["department_label"] = department_names.get(row.get("department_id") or "", "—") or "—"
        row["role_label"] = role_names.get(row.get("role_id") or "", "—") or "—"


def _module_key_from_payload_v1(session: Any, payload: dict[str, Any], context: dict[str, Any] | None) -> str | bool:
    """Modulo pedido na funcao. Sem 'module_key' no payload: None (nao mexe). Invalido ou sem permissao: False.
    Caso contrario: "" (sem modulo) ou a chave do modulo. So o Owner na entidade 1000 altera (pode_gerir_modulos)."""
    if "module_key" not in payload:
        return None
    value = str(payload.get("module_key") or "").strip().lower()
    if not (context or {}).get("pode_gerir_modulos"):
        return False
    if not value:
        return ""
    if value not in {key for key, _label in list_configurable_modules_v1(session)}:
        return False
    return value


class FunctionsAdminRepository(BaseAdminSubprocessRepository):
    def _build_row(self, item: dict[str, Any], system_labels: dict[str, str]) -> dict[str, Any]:
        status_value = _normalize_status(item.get("status"))
        scope_mode = _normalize_scope_mode(item.get("visibility_scope_mode"))
        label = str(item.get("label") or "").strip()
        profile_keys = normalize_profile_keys(item.get("authorization_profiles"))
        system_profile = normalize_user_system_type_v1(item.get("system_profile"))
        organization = {
            key: str(item.get(key) or "") for key in ORGANIZATION_FIELDS if not item.get("inherited")
        }
        return {
            **organization,
            "key": str(item.get("key") or ""),
            "label": label,
            "system_profile": system_profile,
            "system_profile_label": get_user_system_type_label_v1(system_profile, system_labels),
            "status": status_value,
            "status_label": FUNCTIONS_STATUS_LABELS[status_value],
            "visibility_scope_mode": scope_mode,
            "visibility_scope_label": FUNCTIONS_SCOPE_LABELS[scope_mode],
            "entity_number": str(item.get("entity_number") or ""),
            "created_at": str(item.get("created_at") or ""),
            "authorization_profiles": profile_keys,
            "hidden_field_rules": normalize_hidden_field_rules(item.get("hidden_field_rules")),
            # Modulo adicional da funcao (vazio = sempre ativa). Sem modulo ativo, a funcao nao da acesso.
            "module_key": str(item.get("module_key") or "").strip().lower(),
            # Utilizadores a quem a funcao foi atribuida diretamente (ficha do utilizador).
            "user_ids": normalize_user_ids(item.get("user_ids")),
            # Funcao do Owner (herdada, so leitura) e funcao automatica (Dados Basicos).
            "base": bool(item.get("base")),
            # Funcao de sistema com todos os menus da entidade (ex.: Administrador (Owner)).
            "all_menus": bool(item.get("all_menus")),
            "inherited": bool(item.get("inherited")),
            "can_manage": not item.get("inherited"),
            "can_delete": not (item.get("inherited") or item.get("base") or item.get("all_menus")),
            "values": {
                **organization,
                "label": label,
                "visibility_scope_mode": scope_mode,
                "status": status_value,
                "entity_number": str(item.get("entity_number") or ""),
                "authorization_profiles": profile_keys,
                "hidden_field_rules": normalize_hidden_field_rules(item.get("hidden_field_rules")),
                "module_key": str(item.get("module_key") or "").strip().lower(),
            },
        }

    @memo("functions_rows")
    def list_rows(
        self, session: Any, context: dict[str, Any] | None = None, *, with_labels: bool = True
    ) -> list[dict[str, Any]]:
        _menu_config, items = _load_functions(session, context)
        # Funcao com Modulo inativo na entidade do contexto nao aparece na lista (mesma regra do acesso).
        entity_id = _entity_id_from_context(context)
        active_by_module: dict[str, bool] = {}
        visible: list[dict[str, Any]] = []
        for item in items:
            module_key = str(item.get("module_key") or "").strip().lower()
            if module_key and entity_id is not None:
                if module_key not in active_by_module:
                    active_by_module[module_key] = module_active_v1(session, entity_id, module_key)
                if not active_by_module[module_key]:
                    continue
            visible.append(item)
        system_labels = system_profile_labels_v1(load_system_profile_options_v1(session))
        rows = [self._build_row(item, system_labels) for item in visible if str(item.get("key") or "").strip()]
        if with_labels:
            _add_organization_labels_v1(session, context, rows)
        return rows

    def get_for_edit(
        self,
        session: Any,
        edit_key: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        clean_key = str(edit_key or "").strip().lower()
        for row in self.list_rows(session, context, with_labels=False):
            if str(row.get("key") or "").lower() == clean_key:
                return row
        return None

    def save_row(
        self,
        session: Any,
        payload: dict[str, Any],
        *,
        context: dict[str, Any] | None = None,
        edit_key: str = "",
    ) -> tuple[bool, str, str]:
        label = str(payload.get("label") or "").strip()
        if not label:
            return False, "label_required", ""

        clean_edit_key = str(edit_key or "").strip().lower()
        if "system_profile" in payload:
            system_profile = str(payload.get("system_profile") or "").strip().lower()
            if system_profile not in ALLOWED_USER_SYSTEM_TYPES:
                return False, "system_profile_required", ""
            if system_profile == "owner":
                return False, "system_profile_admin_not_allowed", ""
        else:
            # Campo retirado do formulario: a edicao mantem o perfil guardado; a criacao usa User.
            system_profile = "default"
            if clean_edit_key:
                _cfg, current_items = _load_functions(session, context)
                current = next((i for i in current_items if str(i.get("key") or "").lower() == clean_edit_key), None)
                if current is not None:
                    system_profile = normalize_user_system_type_v1(current.get("system_profile"))
        # Admin de entidade (nao owner) so cria funcoes de membros: nao pode dar-se mais acesso.
        # Nas funcoes de administrador da propria entidade pode reduzir (desativar, retirar perfis,
        # mudar o nome) para as poder remover; acrescentar perfis continua so do Owner.
        member_profiles_only = bool((context or {}).get("member_profiles_only"))
        if member_profiles_only and system_profile != "default" and not clean_edit_key:
            return False, "admin_profile_owner_only", ""

        profile_keys = normalize_profile_keys(payload.get("authorization_profiles"))
        if not profile_keys:
            return False, "profile_required", ""
        hidden_rules = normalize_hidden_field_rules(payload.get("hidden_field_rules")) if "hidden_field_rules" in payload else None
        if ALL_PROFILES_VALUE in profile_keys:
            # "Todos os perfis" e exclusivo: guarda o marcador, que vale para todos os perfis ativos.
            if len(profile_keys) > 1:
                return False, "profile_all_exclusive", ""
            profile_keys = [ALL_PROFILES_VALUE]
        else:
            if len(set(profile_keys)) != len(profile_keys):
                return False, "profile_duplicate", ""
            allowed_keys = {str(key).strip().lower() for key in (context or {}).get("allowed_profile_keys") or []}
            if any(key not in allowed_keys for key in profile_keys):
                return False, "profile_not_found", ""

        menu_config, items = _load_functions(session, context)
        clean_edit_key = str(edit_key or "").strip().lower()
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        scope_mode = _normalize_scope_mode(payload.get("visibility_scope_mode"))
        status_value = _normalize_status(payload.get("status"))
        entity_number = str((context or {}).get("entity_number") or "").strip()

        organization = {}
        entity_id = _entity_id_from_context(context)
        for key in ORGANIZATION_FIELDS:
            if key not in payload:
                continue
            value = str(payload[key]).strip()
            if not value:
                organization[key] = None
                continue
            if key == "role_id":
                if not entity_id:
                    return False, "invalid_organization", ""
                if value == ALL_ROLES_VALUE:
                    if not all_roles_label(load_rotulos_v1(session, entity_id)):
                        return False, "invalid_organization", ""
                elif value not in _role_options(session, entity_id):
                    return False, "invalid_organization", ""
                organization[key] = value
                continue
            if value == ALL_DEPARTMENTS_VALUE:
                if not entity_id or not all_departments_label(load_rotulos_v1(session, entity_id)):
                    return False, "invalid_organization", ""
                organization[key] = ALL_DEPARTMENTS_VALUE
                continue
            if not entity_id or not re.fullmatch(r"[1-9][0-9]{0,9}", value) or int(value) > 2147483647:
                return False, "invalid_organization", ""
            identifier = session.scalar(select(Department.id).where(
                Department.entity_id == entity_id, Department.id == int(value), Department.is_active.is_(True)
            ))
            if identifier is None:
                return False, "invalid_organization", ""
            organization[key] = identifier

        # Modulo da funcao: so o Owner na entidade 1000 escolhe; a lista vem de app_modules.
        module_key = _module_key_from_payload_v1(session, payload, context)
        if module_key is False:
            return False, "invalid_module", ""
        module_changes = module_key is not None

        # A opção sem restrição só abrange o departamento validado.
        if organization.get("role_id") == ALL_ROLES_VALUE and not organization.get("department_id"):
            return False, "department_required_for_all_roles", ""

        if clean_edit_key:
            target = next((item for item in items if str(item.get("key") or "").lower() == clean_edit_key), None)
            if target is None:
                return False, "not_found", ""
            if target.get("inherited"):
                return False, "owner_managed", ""
            if (target.get("role_id") == ALL_ROLES_VALUE and "role_id" not in organization
                    and organization.get("department_id", target.get("department_id")) is None):
                return False, "department_required_for_all_roles", ""
            if member_profiles_only and normalize_user_system_type_v1(target.get("system_profile")) != "default":
                current_profiles = set(normalize_profile_keys(target.get("authorization_profiles")))
                if not set(profile_keys) <= current_profiles or system_profile != normalize_user_system_type_v1(
                    target.get("system_profile")
                ):
                    return False, "admin_profile_owner_only", ""
            target.update(
                {
                    "label": label,
                    "system_profile": system_profile,
                    "visibility_scope_mode": scope_mode,
                    "status": status_value,
                    "authorization_profiles": profile_keys,
                    **organization,
                    **({"hidden_field_rules": hidden_rules} if hidden_rules is not None else {}),
                    **({"module_key": module_key or None} if module_changes else {}),
                }
            )
            saved_key = str(target.get("key") or clean_edit_key)
        else:
            saved_key = build_function_key(label)
            existing_keys = {str(item.get("key") or "").lower() for item in items}
            base_key = saved_key
            suffix = 2
            while saved_key in existing_keys:
                saved_key = f"{base_key}_{suffix}"
                suffix += 1
            items.append(
                {
                    "key": saved_key,
                    "label": label,
                    "system_profile": system_profile,
                    "visibility_scope_mode": scope_mode,
                    "status": status_value,
                    "entity_number": entity_number,
                    "authorization_profiles": profile_keys,
                    "hidden_field_rules": hidden_rules or [],
                    "module_key": module_key or None,
                    **organization,
                    "created_at": now,
                }
            )

        if not _store_functions(session, context, menu_config, items):
            return False, "menu_not_found", ""
        return True, "saved", saved_key

    def delete_row(
        self,
        session: Any,
        edit_key: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        clean_key = str(edit_key or "").strip().lower()
        menu_config, items = _load_functions(session, context)
        target = next((item for item in items if str(item.get("key") or "").lower() == clean_key), None)
        if target is None:
            return False, "not_found"
        if target.get("inherited") or target.get("base") or target.get("all_menus"):
            return False, "owner_managed"
        # Funcoes guardadas na propria entidade: a entidade e responsavel e pode remove-las.
        if _normalize_status(target.get("status")) == "ativo":
            return False, "active_function"
        items = [item for item in items if str(item.get("key") or "").lower() != clean_key]
        if not _store_functions(session, context, menu_config, items):
            return False, "menu_not_found"
        return True, "deleted"


__all__ = [
    "FunctionsAdminRepository",
    "build_function_key",
]


########################################################################################
# Funcoes atribuidas diretamente a um utilizador (ficha do utilizador > Funcoes administrativas).
# Guardadas em cada funcao (lista user_ids) nos dados da entidade, junto das proprias funcoes.
# Regra de acesso: ver services/access_filter.py (atribuidas substituem a regra do Perfil no sistema).
########################################################################################


def actor_manages_only_member_functions_v1(entity_permissions: dict[str, Any] | None) -> bool:
    """Admin de entidade (nao owner) so gere funcoes de membros (Perfil no sistema User)."""
    permissions = entity_permissions or {}
    return not permissions.get(
        "can_manage_tenant_structure", permissions.get("can_manage_all_entities", False)
    )


def list_assignable_functions_v1(
    session: Any,
    entity_id: int | None,
    *,
    member_profiles_only: bool = False,
) -> list[tuple[str, str]]:
    """Funcoes ativas que podem ser atribuidas: as da entidade e as do Owner para todas as entidades.

    Admin de entidade: so funcoes de membros. As automaticas (Dados Basicos) nunca se atribuem.
    """
    _menu_config, items = _load_functions(session, {"entity_id": entity_id})
    options: list[tuple[str, str]] = []
    for item in items:
        key = str(item.get("key") or "").strip().lower()
        if not key or _normalize_status(item.get("status")) != "ativo":
            continue
        if item.get("base"):
            continue
        if member_profiles_only and normalize_user_system_type_v1(item.get("system_profile")) != "default":
            continue
        options.append((key, str(item.get("label") or key)))
    return options


def list_base_functions_v1(session: Any, entity_id: int | None) -> list[tuple[str, str]]:
    """Funcoes automaticas ativas (ex.: Dados Basicos): aplicam-se a todos os utilizadores."""
    _menu_config, items = _load_functions(session, {"entity_id": entity_id})
    return [
        (str(item.get("key") or "").strip().lower(), str(item.get("label") or item.get("key") or ""))
        for item in items
        if item.get("base") and _normalize_status(item.get("status")) == "ativo" and str(item.get("key") or "").strip()
    ]


def user_functions_entity_id_v1(
    session: Any, user_entity_id: int, *, admin_tab: str, entity_permissions: dict[str, Any]
) -> int:
    """Entidade de onde vem a lista de funcoes da ficha.

    Na aba Administradores do sistema (so Owner) sao as funcoes da entidade Owner (as da aba
    Funcoes administrativas da 1000); nas restantes, as da entidade do utilizador.
    """
    if str(admin_tab or "").strip().lower() == "admin_sistema" and entity_permissions.get("can_manage_all_entities"):
        owner_id = owner_entity_id_v1(session)
        if owner_id is not None:
            return int(owner_id)
    return int(user_entity_id)


def list_unmanaged_user_functions_v1(
    session: Any, entity_id: int | None, user_id: int, manageable_keys: set[str]
) -> list[tuple[str, str]]:
    """Funcoes ativas atribuidas ao utilizador que o ator nao pode gerir (ex.: LEGADO para um admin de entidade).

    Aparecem na ficha so para leitura: a atribuicao vale e tem de ser visivel no dado mestre.
    """
    _menu_config, items = _load_functions(session, {"entity_id": entity_id})
    return [
        (str(item.get("key") or "").strip().lower(), str(item.get("label") or item.get("key") or ""))
        for item in items
        if str(item.get("key") or "").strip()
        and not item.get("base")
        and _normalize_status(item.get("status")) == "ativo"
        and int(user_id) in normalize_user_ids(item.get("user_ids"))
        and str(item.get("key") or "").strip().lower() not in manageable_keys
    ]


def get_user_function_keys_v1(session: Any, entity_id: int | None, user_id: int) -> list[str]:
    _menu_config, items = _load_functions(session, {"entity_id": entity_id})
    return [
        str(item.get("key") or "").strip().lower()
        for item in items
        if int(user_id) in normalize_user_ids(item.get("user_ids")) and str(item.get("key") or "").strip()
    ]


def set_user_function_keys_v1(
    session: Any,
    entity_id: int | None,
    user_id: int,
    function_keys: list[str],
    *,
    allowed_keys: list[str],
) -> tuple[bool, str]:
    """Atribui ao utilizador exatamente function_keys, entre as funcoes que o ator pode gerir.

    Funcoes fora de allowed_keys nao sao tocadas (um admin de entidade nao retira o que nao ve).
    """
    clean_keys = normalize_profile_keys(function_keys)
    allowed = {str(key).strip().lower() for key in allowed_keys}
    if len(set(clean_keys)) != len(clean_keys):
        return False, "function_duplicate"
    if any(key not in allowed for key in clean_keys):
        return False, "function_not_allowed"

    menu_config, items = _load_functions(session, {"entity_id": entity_id})
    wanted = set(clean_keys)
    changed = False
    # Funcoes herdadas do Owner: a atribuicao fica guardada na propria funcao, nos dados do Owner.
    inherited_ids: dict[str, list[int]] = {}
    for item in items:
        key = str(item.get("key") or "").strip().lower()
        if key not in allowed:
            continue
        ids = normalize_user_ids(item.get("user_ids"))
        has_user = int(user_id) in ids
        if key in wanted and not has_user:
            new_ids = sorted(ids + [int(user_id)])
        elif key not in wanted and has_user:
            new_ids = [value for value in ids if value != int(user_id)]
        else:
            continue
        if item.get("inherited"):
            inherited_ids[key] = new_ids
        else:
            item["user_ids"] = new_ids
            changed = True
    if not changed and not inherited_ids:
        return True, "unchanged"
    if changed and not _store_functions(session, {"entity_id": entity_id}, menu_config, items):
        return False, "menu_not_found"
    if inherited_ids:
        owner_id = owner_entity_id_v1(session)
        owner_items = [
            dict(item)
            for item in (get_entity_menu_data(session, owner_id, FUNCTIONS_MENU_KEY, FUNCTIONS_MENU_CONFIG_KEY, []) or [])
            if isinstance(item, dict)
        ]
        for item in owner_items:
            key = str(item.get("key") or "").strip().lower()
            if key in inherited_ids:
                item["user_ids"] = inherited_ids[key]
        if not _store_functions(session, {"entity_id": owner_id}, menu_config, owner_items):
            return False, "menu_not_found"
    return True, "saved"
