"""Identidade das opções do campo Cargo na configuração do vínculo."""

from __future__ import annotations

import json
from uuid import NAMESPACE_URL, uuid4, uuid5

ROLE_EDIT_ERROR = "Para manter os perfis associados, altere um nome de cargo de cada vez e guarde antes de adicionar ou remover cargos."


# ###################################################################################
# (1) Origem e identidade das opções
# ###################################################################################
def _choices(menu: str, config: dict) -> tuple[str, dict[str, str]]:
    from appgenesis.services.contactos_view import DEPARTMENT_RULE_KEY
    from appgenesis.services.department_memberships import READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS
    from appgenesis.services.profile import resolve_field_list_options_v1

    for rule in config.get("process_quantity_fields") or []:
        if not isinstance(rule, dict):
            continue
        if (rule.get("key") != DEPARTMENT_RULE_KEY
                and rule.get("read_only_source") != READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS):
            continue
        keys = rule.get("repeated_field_keys")
        if not isinstance(keys, list) or len(keys) < 2:
            continue
        field = next((f for f in config.get("additional_fields") or []
                      if isinstance(f, dict) and f.get("key") == keys[1]), None)
        if not field or field.get("list_source_type", "manual") != "manual":
            break
        list_key = field.get("manual_list_key") or field.get("list_key")
        if not list_key:
            break
        options = resolve_field_list_options_v1(
            current_menu_key=menu, field_definition=field, sidebar_menu_settings=[{**config, "key": menu}],
        )
        return list_key, {item["value"]: item["label"] for item in options if item["status"] == "active"}
    return "", {}


def _seeds(config: dict, list_key: str) -> dict:
    saved = config.get("role_choice_keys")
    if isinstance(saved, dict) and saved.get("list_key") == list_key and isinstance(saved.get("keys"), dict):
        return saved["keys"]
    return {}


def role_options(menu: str, config: dict, entity_id: int) -> dict[str, str]:
    return {key: label for key, (_, label) in role_values(menu, config, entity_id).items()}


def role_values(menu: str, config: dict, entity_id: int) -> dict[str, tuple[str, str]]:
    list_key, choices = _choices(menu, config)
    seeds = _seeds(config, list_key)
    # O valor inicial reproduz exatamente os UUIDs dos perfis gravados antes desta versão.
    return {
        uuid5(NAMESPACE_URL, json.dumps([int(entity_id), list_key, seeds.get(value, value)])).hex: (value, label)
        for value, label in choices.items()
    }


# ###################################################################################
# (2) Guardar a identidade no mesmo JSON e na mesma transação da lista
# ###################################################################################
def preserve_role_choices(menu: str, config: dict, **updates: list) -> bool:
    from appgenesis.services.contactos_view import CONTACTOS_VIEW_MENU_KEY, MEU_PERFIL_MENU_KEY

    if menu not in (CONTACTOS_VIEW_MENU_KEY, MEU_PERFIL_MENU_KEY):
        return True
    old_key, old = _choices(menu, config)
    key, new = _choices(menu, {**config, **updates})
    if not key or key != old_key or old == new:
        return True
    seeds = _seeds(config, key)
    kept = {value: seeds.get(value, value) for value in new if value in old}
    removed, added = old.keys() - new.keys(), new.keys() - old.keys()
    # O editor CSV não envia IDs. Só uma substituição isolada é inequívoca.
    if removed and added:
        if len(removed) != 1 or len(added) != 1:
            return False
        previous = removed.pop()
        kept[added.pop()] = seeds.get(previous, previous)
    for value in added:
        kept[value] = uuid4().hex
    config["role_choice_keys"] = {"list_key": key, "keys": kept}
    return True
