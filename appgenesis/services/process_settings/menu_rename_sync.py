"""Sincroniza os textos visiveis quando o nome de um menu muda (ex.: Membresia -> Colaborador).

So muda o texto que e exatamente o nome antigo (sem distinguir maiusculas/acentos): rotulos
singular/plural da lista, cabecalhos do proprio menu e nome dos perfis de autorizacao com esse
menu de origem. Chaves internas (menu_key, custom_*) nunca mudam.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

MENU_RENAME_LABEL_KEYS = ("singular_label", "plural_label", "admin_subprocess_plural_label")
_AUTH_PROFILE_LABEL_KEYS = ("custom_perfil", "custom_nome_do_perfil")
_AUTH_PROFILE_FALLBACK_LABEL_KEY = "process__perfil_de_autorizacao__custom_perfil"


def _same_text(value: Any, old_label: str) -> bool:
    def fold(raw: Any) -> str:
        decomposed = unicodedata.normalize("NFD", str(raw or "").strip().lower())
        return "".join(char for char in decomposed if not unicodedata.combining(char))

    return isinstance(value, str) and bool(fold(old_label)) and fold(value) == fold(old_label)


def sync_menu_config_labels_v1(menu_config: dict[str, Any], old_label: str, new_label: str) -> list[str]:
    """Muda (no proprio dict) os textos iguais ao nome antigo; devolve o que mudou."""
    changes: list[str] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in MENU_RENAME_LABEL_KEYS and _same_text(value, old_label):
                    node[key] = new_label
                    changes.append(f"{path}{key}")
                else:
                    walk(value, f"{path}{key}.")
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, f"{path}{index}.")

    walk(menu_config, "")
    for field in menu_config.get("additional_fields") or []:
        if (
            isinstance(field, dict)
            and str(field.get("field_type") or "").strip().lower() == "header"
            and _same_text(field.get("label"), old_label)
        ):
            field["label"] = new_label
            changes.append(f"cabecalho {field.get('key')}")
    return changes


def sync_auth_profile_names_v1(
    session: Session, entity_id: int, menu_key: str, old_label: str, new_label: str
) -> list[str]:
    """Perfis de autorizacao da entidade com este menu de origem e nome igual ao antigo."""
    from appgenesis.admin_subprocesses.repositories.auth_profile_entity_store import (
        load_entity_auth_profile_store_v1,
        save_entity_auth_profile_store_v1,
    )
    from appgenesis.services.profile import (
        build_menu_process_records_storage_key,
        parse_member_profile_fields,
        parse_menu_process_records,
        serialize_member_profile_fields,
        serialize_menu_process_records,
    )

    store = load_entity_auth_profile_store_v1(session, entity_id)
    fields = parse_member_profile_fields(store.profile_custom_fields)
    records_key = build_menu_process_records_storage_key("perfil_de_autorizacao")
    records = parse_menu_process_records(fields.get(records_key))
    clean_menu_key = str(menu_key or "").strip().lower()
    changes: list[str] = []
    for record in records:
        values = record.get("values") if isinstance(record.get("values"), dict) else {}
        if str(values.get("__menu_origem") or "").strip().lower() != clean_menu_key:
            continue
        changed = False
        for label_key in _AUTH_PROFILE_LABEL_KEYS:
            if _same_text(values.get(label_key), old_label):
                values[label_key] = new_label
                changed = True
        if changed:
            changes.append(f"perfil {values.get('__key') or record.get('record_id')}")
    if not changes:
        return []
    fields[records_key] = serialize_menu_process_records(records)
    if _same_text(fields.get(_AUTH_PROFILE_FALLBACK_LABEL_KEY), old_label):
        fields[_AUTH_PROFILE_FALLBACK_LABEL_KEY] = new_label
    store.profile_custom_fields = serialize_member_profile_fields(fields)
    save_entity_auth_profile_store_v1(session, store)
    return changes


def sync_menu_rename_auth_profiles_v1(session: Session, menu_key: str, old_label: str, new_label: str) -> list[str]:
    """Aplica aos perfis de todas as entidades que tem este menu (mesmo alcance do UPDATE do nome)."""
    if _same_text(new_label, old_label):
        return []
    entity_ids = session.execute(
        text(
            "SELECT DISTINCT entity_id FROM sidebar_menu_settings WHERE lower(trim(menu_key)) = :menu_key"
        ),
        {"menu_key": str(menu_key or "").strip().lower()},
    ).scalars().all()
    changes: list[str] = []
    for entity_id in entity_ids:
        changes.extend(sync_auth_profile_names_v1(session, int(entity_id), menu_key, old_label, new_label))
    return changes
