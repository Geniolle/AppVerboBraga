from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from appgenesis.services.department_memberships import (
    READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS,
    normalize_scale_rule_options,
    split_department_rule_keys,
)
from appgenesis.services.process_settings.role_choices import ROLE_EDIT_ERROR, preserve_role_choices
from appgenesis.services.process_settings.normalizers import (
    menu_row_entity_id_v1,
    ADDITIONAL_FIELD_DEFAULT_SIZE,
    ADDITIONAL_FIELD_DEFAULT_TYPE,
    ADDITIONAL_FIELD_TEXTUAL_TYPES,
    ADDITIONAL_FIELD_MAX_SIZE,
    MENU_CONFIG_SIDEBAR_GLOBAL_REFRESH_VERSION_KEY,
    SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS,
    _build_custom_field_key_from_label,
    _build_group_scoped_custom_field_key,
    _get_additional_field_group_key,
    _load_menu_config,
    _menu_exists,
    _normalize_additional_field_type,
    _normalize_additional_field_button_style_for_type,
    _normalize_custom_field_key,
    _normalize_menu_key,
    _normalize_sentence_case_text,
    _resolve_legacy_menu_alias,
    ensure_sidebar_menu_settings_defaults,
)


PT_PT_LABEL_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    (r"\bACRONIMO\b", "ACRÓNIMO"),
    (r"\bCODIGO\b", "CÓDIGO"),
    (r"\bPAIS\b", "PAÍS"),
    (r"\bNUMERO\b", "NÚMERO"),
    (r"\bRESPONSAVEL\b", "RESPONSÁVEL"),
    (r"\bFREGESIA\b", "FREGUESIA"),
    (r"\bSOCIAS\b", "SOCIAIS"),
    (r"\bENDERECO\b", "ENDEREÇO"),
    (r"\bDESCRICAO\b", "DESCRIÇÃO"),
    (r"\bINFORMACOES\b", "INFORMAÇÕES"),
    (r"\bCONFIGURACOES\b", "CONFIGURAÇÕES"),
    (r"\bENTEDIDADE\b", "ENTIDADE"),
)


ADDITIONAL_FIELD_KEEP_UPPERCASE_TOKENS = {"EBVV", "RHEMA"}


AUTO_FILL_LOGGED_USER_V1 = "utilizador_logado"
AUTO_FILL_LOGGED_ENTITY_V1 = "entidade_logada"
# Lista: ao criar vem preenchida quando so ha uma opcao; depois de gravada nao muda (ex.: Escala > Departamento).
AUTO_FILL_INHERITED_V1 = "herdado"

def _normalize_sentence_case_label_keep_acronyms(raw_label: str) -> str:
    words = _normalize_sentence_case_text(raw_label).split(" ")
    return " ".join(
        word.upper() if word.upper() in ADDITIONAL_FIELD_KEEP_UPPERCASE_TOKENS else word
        for word in words
    )


def _normalize_additional_field_label(raw_label: Any) -> str:
    return _normalize_additional_field_label_cached(str(raw_label or ""))


# Funcao pura (texto + constantes do modulo); chamada dezenas de milhares de vezes por pedido.
@lru_cache(maxsize=8192)
def _normalize_additional_field_label_cached(clean_label: str) -> str:
    clean_label = " ".join(clean_label.strip().split())
    if not clean_label:
        return ""
    clean_label = clean_label.upper()
    for pattern, replacement in PT_PT_LABEL_REPLACEMENTS:
        clean_label = re.sub(pattern, replacement, clean_label)
    return _normalize_sentence_case_label_keep_acronyms(clean_label)


def _normalize_additional_field_size(raw_size: Any, field_type: str) -> int | None:
    if field_type not in ADDITIONAL_FIELD_TEXTUAL_TYPES:
        return None
    try:
        parsed_size = int(str(raw_size or "").strip())
    except (TypeError, ValueError):
        parsed_size = ADDITIONAL_FIELD_DEFAULT_SIZE
    parsed_size = max(1, min(parsed_size, ADDITIONAL_FIELD_MAX_SIZE))
    return parsed_size


def _normalize_additional_field_required(raw_required: Any) -> bool:
    if isinstance(raw_required, bool):
        return raw_required
    clean_value = str(raw_required or "").strip().lower()
    return clean_value in {"1", "true", "sim", "yes", "on"}


def get_menu_process_additional_fields(
    menu_config: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not isinstance(menu_config, dict):
        return []
    return normalize_menu_process_additional_fields(
        menu_config.get("additional_fields")
    )


OCCUPATION_VALUES_V1 = ("normal", "full", "alone", "multiply")

# Ocupacao da linha: quantos campos ficam na mesma linha (1 a 10). 0 = Padrao (regra global, 3 por linha).
ROW_SIZE_MIN_V1 = 1
ROW_SIZE_MAX_V1 = 10


def _normalize_row_size_v1(raw_item: dict[str, Any], item_type: str = "") -> int:
    if item_type == "header":
        return 0
    raw_value = raw_item.get("row_size")
    if isinstance(raw_value, bool):
        return 0
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return 0
    if ROW_SIZE_MIN_V1 <= value <= ROW_SIZE_MAX_V1:
        return value
    return 0


def _normalize_occupation_v1(raw_item: dict[str, Any], item_type: str = "") -> str:
    """Ocupacao do campo no formulario. Dados antigos: full_width -> full, line_alone -> alone.
    Texto longo sem ocupacao gravada ocupa a linha sozinha (comportamento antigo)."""
    value = str(raw_item.get("occupation") or "").strip().lower()
    if value in OCCUPATION_VALUES_V1:
        return value
    if raw_item.get("line_alone") is True:
        return "alone"
    if raw_item.get("full_width") is True:
        return "full"
    if item_type == "longtext":
        return "alone"
    return "normal"


def _get_additional_field_group_key_v1(field_type: Any) -> str:
    return _get_additional_field_group_key(field_type)


def normalize_menu_process_additional_fields_v1(
    raw_fields: Any,
) -> list[dict[str, Any]]:
    if not isinstance(raw_fields, (list, tuple, set)):
        return []

    normalized: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    seen_labels_by_group: dict[str, set[str]] = {"header": set(), "group": set(), "field": set()}
    label_groups: dict[str, set[str]] = {}

    for raw_item in raw_fields:
        if isinstance(raw_item, dict):
            item_label = _normalize_additional_field_label(raw_item.get("label"))
            item_type = _normalize_additional_field_type(
                raw_item.get("field_type", raw_item.get("type"))
            )
        else:
            item_label = _normalize_additional_field_label(raw_item)
            item_type = ADDITIONAL_FIELD_DEFAULT_TYPE

        if not item_label:
            continue

        label_groups.setdefault(item_label.lower(), set()).add(
            _get_additional_field_group_key_v1(item_type)
        )

    for row_index, raw_item in enumerate(raw_fields):
        item_label = ""
        item_key = ""
        item_type = ADDITIONAL_FIELD_DEFAULT_TYPE
        item_size: int | None = None
        item_is_required = False
        item_list_key = ""

        if isinstance(raw_item, dict):
            item_label = _normalize_additional_field_label(raw_item.get("label"))
            item_key = _normalize_custom_field_key(str(raw_item.get("key") or ""))
            item_type = _normalize_additional_field_type(
                raw_item.get("field_type", raw_item.get("type"))
            )
            item_size = _normalize_additional_field_size(
                raw_item.get("size", raw_item.get("max_length")),
                item_type,
            )
            item_is_required = _normalize_additional_field_required(
                raw_item.get("is_required", raw_item.get("required"))
            )
            item_list_key = _normalize_menu_key(
                raw_item.get("list_key", raw_item.get("listKey", ""))
            )
        else:
            item_label = _normalize_additional_field_label(raw_item)
            item_type = ADDITIONAL_FIELD_DEFAULT_TYPE
            item_size = _normalize_additional_field_size(
                ADDITIONAL_FIELD_DEFAULT_SIZE,
                item_type,
            )
            item_is_required = False

        if not item_label:
            continue

        field_group_key = _get_additional_field_group_key_v1(item_type)
        normalized_label_key = item_label.lower()
        if normalized_label_key in seen_labels_by_group[field_group_key]:
            continue

        seen_labels_by_group[field_group_key].add(normalized_label_key)

        candidate_key = item_key or (
            _build_group_scoped_custom_field_key(item_label, item_type)
            if len(label_groups.get(normalized_label_key, set())) > 1
            else _build_custom_field_key_from_label(item_label)
        )
        unique_key = candidate_key
        suffix_index = 2

        while unique_key in seen_keys:
            unique_key = f"{candidate_key}_{suffix_index}"
            suffix_index += 1

        seen_keys.add(unique_key)

        normalized_item: dict[str, Any] = {
            "key": unique_key,
            "label": item_label,
            "field_type": item_type,
            "is_required": bool(item_is_required and item_type not in {"header", "group"}),
            "display_order": row_index,
        }

        if item_size is not None:
            normalized_item["size"] = item_size

        item_button_style = _normalize_additional_field_button_style_for_type(
            item_type, raw_item.get("button_style")
        )
        if item_button_style:
            normalized_item["button_style"] = item_button_style

        if item_type == "list" and item_list_key:
            normalized_item["list_key"] = item_list_key

        normalized.append(normalized_item)

    return normalized


def _rebuild_menu_process_hierarchy_from_additional_fields_v1(
    menu_config: dict[str, Any],
    normalized_fields: list[dict[str, Any]],
) -> dict[str, Any]:
    previous_additional_fields = normalize_menu_process_additional_fields(
        menu_config.get("additional_fields")
    )

    previous_field_keys = {
        str(item.get("key") or "").strip().lower()
        for item in previous_additional_fields
        if str(item.get("key") or "").strip()
    }

    existing_visible_raw = menu_config.get("process_visible_fields")
    has_existing_visible_config = isinstance(existing_visible_raw, list) and bool(
        existing_visible_raw
    )

    existing_visible_keys = {
        str(raw_key or "").strip().lower()
        for raw_key in (existing_visible_raw or [])
        if str(raw_key or "").strip()
    }

    visible_order: list[str] = []
    visible_headers: list[str] = []
    visible_rows: list[dict[str, Any]] = []
    field_header_map: dict[str, str] = {}

    # Cabeçalho escolhido em Configuração dos campos fica gravado em process_visible_field_rows.
    # Campos já existentes mantêm esse cabeçalho; só campos novos herdam o cabeçalho acima na lista.
    saved_header_by_field: dict[str, str] = {}
    for saved_row in existing_visible_raw_rows(menu_config):
        saved_field_key = str(saved_row.get("field_key") or "").strip().lower()
        if saved_field_key:
            saved_header_by_field[saved_field_key] = str(
                saved_row.get("header_key") or ""
            ).strip().lower()
    header_keys_in_fields = {
        str(item.get("key") or "").strip().lower()
        for item in normalized_fields
        if str(item.get("field_type") or "").strip().lower() == "header"
    }

    active_header_key = ""

    for field_index, field_item in enumerate(normalized_fields):
        field_key = str(field_item.get("key") or "").strip().lower()

        if not field_key:
            continue

        field_type = str(field_item.get("field_type") or "").strip().lower()
        is_new_field = field_key not in previous_field_keys

        should_be_visible = (
            not has_existing_visible_config
            or field_key in existing_visible_keys
            or is_new_field
            or field_item.get("is_process_condition")
            or field_type == "header"
        )

        if field_type == "header":
            active_header_key = field_key

            if should_be_visible and field_key not in visible_order:
                visible_order.append(field_key)

            if should_be_visible and field_key not in visible_headers:
                visible_headers.append(field_key)

            continue

        if not should_be_visible:
            continue

        if field_key not in visible_order:
            visible_order.append(field_key)

        # CONDICAO nao tem cabecalho proprio na lista: usa sempre o cabecalho anterior (nao o salvo vazio).
        if field_item.get("is_process_condition"):
            field_header_key = active_header_key
        elif field_item.get("header_key"):
            field_header_key = str(field_item.get("header_key") or "").strip().lower()
            if field_header_key == "__auto__":
                field_header_key = active_header_key
            elif field_header_key not in header_keys_in_fields:
                field_header_key = ""
        elif not is_new_field and field_key in saved_header_by_field:
            field_header_key = saved_header_by_field[field_key]
            if field_header_key not in header_keys_in_fields:
                field_header_key = ""
        else:
            field_header_key = active_header_key

        if field_header_key:
            field_header_map[field_key] = field_header_key

        visible_rows.append(
            {
                "field_key": field_key,
                "header_key": field_header_key,
                "display_order": field_index,
            }
        )

    # Campos built-in (nome, telefone, ...) não estão na lista de campos adicionais: manter as suas linhas e cabeçalho.
    builtin_rows: list[dict[str, Any]] = []
    for previous_row in existing_visible_raw_rows(menu_config):
        builtin_key = str(previous_row.get("field_key") or "").strip().lower()
        if not builtin_key or builtin_key.startswith("custom_") or builtin_key in previous_field_keys:
            continue
        builtin_header = str(previous_row.get("header_key") or "").strip().lower()
        builtin_rows.append({"field_key": builtin_key, "header_key": builtin_header, "display_order": -1})
        if builtin_header:
            field_header_map[builtin_key] = builtin_header
    visible_order = [str(row["field_key"]) for row in builtin_rows] + visible_order
    visible_rows = builtin_rows + visible_rows

    used_headers = {
        str(row.get("header_key") or "").strip().lower()
        for row in visible_rows
        if str(row.get("header_key") or "").strip()
    }

    visible_order = [
        field_key
        for field_key in visible_order
        if field_key not in visible_headers or field_key in used_headers
    ]

    visible_headers = [
        header_key for header_key in visible_headers if header_key in used_headers
    ]

    menu_config["additional_fields"] = normalized_fields
    menu_config["process_visible_fields"] = visible_order
    menu_config["process_visible_headers"] = visible_headers
    menu_config["process_visible_field_rows"] = visible_rows
    menu_config["process_visible_field_header_map"] = field_header_map
    menu_config["process_visible_fields_configured"] = True

    legacy_visible_fields: list[str] = []
    emitted_legacy_keys: set[str] = set()
    active_header_key = ""

    for row in visible_rows:
        field_key = str(row.get("field_key") or "").strip().lower()
        header_key = str(row.get("header_key") or "").strip().lower()

        if header_key and header_key != active_header_key:
            if header_key not in emitted_legacy_keys:
                legacy_visible_fields.append(header_key)
                emitted_legacy_keys.add(header_key)

            active_header_key = header_key

        if not header_key:
            active_header_key = ""

        if not field_key or field_key in emitted_legacy_keys:
            continue

        legacy_visible_fields.append(field_key)
        emitted_legacy_keys.add(field_key)

    menu_config["visible_fields"] = legacy_visible_fields
    menu_config["visible_field_headers"] = field_header_map

    return menu_config


def update_sidebar_menu_additional_fields_v4(
    session: Session,
    menu_key: str,
    fields: list[dict[str, Any]],
    *, commit: bool = True,
) -> tuple[bool, str]:
    # APPGENESIS_PROCESS_CREATE_EDIT_FLOW_V4_ADDITIONAL_FIELDS_SAVE_START
    clean_menu_key = _resolve_legacy_menu_alias(menu_key)

    if not clean_menu_key:
        return False, "Menu inválido."

    # APPGENESIS_PROCESS_CREATE_EDIT_FLOW_V6_PROTECTED_GUARD
    if clean_menu_key in SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS:
        return False, "Este processo nao permite campos adicionais."

    ensure_sidebar_menu_settings_defaults(session)

    if not _menu_exists(session, clean_menu_key):
        return False, "Menu não encontrado."

    menu_config = _load_menu_config(session, clean_menu_key)

    # O editor de Campos adicionais nao envia o layout (auto_fill, state_after, ...): preserva o gravado.
    previous_by_key = {
        str(item.get("key") or "").strip().lower(): item
        for item in normalize_menu_process_additional_fields(menu_config.get("additional_fields"))
    }
    for raw_item in fields or []:
        if not isinstance(raw_item, dict):
            continue
        # A finalidade só é alterada pelo editor de layout validado.
        raw_item.pop("message_purpose", None)
        previous_item = previous_by_key.get(str(raw_item.get("key") or "").strip().lower())
        if not previous_item:
            continue
        if "header_key" not in raw_item and "header_key" in previous_item:
            raw_item["header_key"] = previous_item["header_key"]
        # Ao editar opções em linha o seletor de listas fica vazio. Manter a chave original.
        if (previous_item.get("manual_list_items") and raw_item.get("manual_list_items")
                and not (raw_item.get("manual_list_key") or raw_item.get("list_key"))):
            raw_item["manual_list_key"] = previous_item.get("manual_list_key")
        for layout_key in PROCESS_FIELD_LAYOUT_KEYS_V1:
            if layout_key not in raw_item and layout_key in previous_item:
                raw_item[layout_key] = previous_item[layout_key]

    normalized_fields = normalize_menu_process_additional_fields(fields)
    if not preserve_role_choices(clean_menu_key, menu_config, additional_fields=normalized_fields):
        return False, ROLE_EDIT_ERROR
    menu_config = _rebuild_menu_process_hierarchy_from_additional_fields_v1(
        menu_config,
        normalized_fields,
    )
    _sync_condition_quantity_rules_v1(
        menu_config,
        normalized_fields,
        menu_config.get("process_visible_field_header_map") or {},
    )

    refresh_token = str(uuid4())
    menu_config["process_additional_fields_refresh_version"] = refresh_token
    menu_config[MENU_CONFIG_SIDEBAR_GLOBAL_REFRESH_VERSION_KEY] = refresh_token

    session.execute(
        text(
            """
            UPDATE sidebar_menu_settings
            SET menu_config = :menu_config
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            """
        ),
        {
            "menu_key": clean_menu_key,
            "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key),
            "menu_config": json.dumps(menu_config, ensure_ascii=False),
        },
    )
    if commit:
        session.commit()

    return True, ""
    # APPGENESIS_PROCESS_CREATE_EDIT_FLOW_V4_ADDITIONAL_FIELDS_SAVE_END


def update_sidebar_menu_additional_fields_v1(
    session: Session,
    menu_key: str,
    fields: list[dict[str, Any]],
) -> tuple[bool, str]:
    return update_sidebar_menu_additional_fields_v4(
        session,
        menu_key,
        fields,
    )


def move_sidebar_menu_additional_field(
    session: Session,
    menu_key: str,
    field_key: str,
    direction: str,
) -> tuple[bool, str]:
    """
    Move um campo adicional para cima ou para baixo no formulário.
    Se o campo for do tipo 'header' (Cabeçalho), move o bloco inteiro junto com os campos abaixo.
    """
    clean_menu_key = _resolve_legacy_menu_alias(menu_key)

    if not clean_menu_key:
        return False, "Menu inválido."

    if clean_menu_key in SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS:
        return False, "Este processo não permite mover campos."

    clean_direction = str(direction or "").strip().lower()
    if clean_direction not in {"up", "down"}:
        return False, "Direção inválida."

    if not _menu_exists(session, clean_menu_key):
        return False, "Menu não encontrado."

    raw_config = session.execute(
        text(
            """
            SELECT menu_config
            FROM sidebar_menu_settings
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            LIMIT 1
            """
        ),
        {"menu_key": clean_menu_key, "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key)},
    ).scalar_one_or_none()

    menu_config: dict[str, Any] = {}

    if isinstance(raw_config, str) and raw_config.strip():
        try:
            parsed_config = json.loads(raw_config)
            if isinstance(parsed_config, dict):
                menu_config = parsed_config
        except json.JSONDecodeError:
            menu_config = {}

    # Usa o normalizador completo: o v1 descarta auto_fill, state_after, keep_order e form_width.
    normalized_fields = normalize_menu_process_additional_fields(
        menu_config.get("additional_fields")
    )

    if not normalized_fields:
        return False, "Nenhum campo adicional encontrado."

    clean_field_key = str(field_key or "").strip().lower()

    # Encontrar o índice do campo
    field_index = None
    for idx, field in enumerate(normalized_fields):
        if str(field.get("key") or "").strip().lower() == clean_field_key:
            field_index = idx
            break

    if field_index is None:
        return False, "Campo não encontrado."

    field_type = (
        str(normalized_fields[field_index].get("field_type") or "").strip().lower()
    )

    # Determinar o bloco a mover
    if field_type == "header":
        # Se for header, mover o bloco inteiro (header + campos seguintes até próximo header)
        block_start = field_index
        block_end = field_index
        for idx in range(field_index + 1, len(normalized_fields)):
            next_field_type = (
                str(normalized_fields[idx].get("field_type") or "").strip().lower()
            )
            if next_field_type == "header":
                break
            block_end = idx
    else:
        # Campo normal, mover apenas ele
        block_start = field_index
        block_end = field_index

    # Calcular o alvo
    if clean_direction == "up":
        if block_start <= 0:
            return False, "Este campo já está no topo."
        target_index = block_start - 1
    else:
        if block_end >= len(normalized_fields) - 1:
            return False, "Este campo já está no fim."
        target_index = block_end + 1

    # Se o alvo é um header, ajustar
    target_type = (
        str(normalized_fields[target_index].get("field_type") or "").strip().lower()
    )
    if target_type == "header":
        if clean_direction == "up":
            # Mover para antes do header
            target_index = target_index
        else:
            # Mover para depois do bloco do header
            for idx in range(target_index + 1, len(normalized_fields)):
                next_field_type = (
                    str(normalized_fields[idx].get("field_type") or "").strip().lower()
                )
                if next_field_type == "header":
                    break
                target_index = idx
            target_index = min(target_index + 1, len(normalized_fields) - 1)

    # Executar a troca
    if clean_direction == "up":
        # Remover bloco atual e inserir antes do alvo
        block = normalized_fields[block_start : block_end + 1]
        normalized_fields = (
            normalized_fields[:target_index]
            + block
            + normalized_fields[target_index:block_start]
            + normalized_fields[block_end + 1 :]
        )
    else:
        # Remover bloco atual e inserir depois do alvo
        block = normalized_fields[block_start : block_end + 1]
        normalized_fields = (
            normalized_fields[:block_start]
            + normalized_fields[block_end + 1 : target_index + 1]
            + block
            + normalized_fields[target_index + 1 :]
        )

    # Reconstruir a hierarquia e salvar
    menu_config = _rebuild_menu_process_hierarchy_from_additional_fields_v1(
        menu_config,
        normalized_fields,
    )

    session.execute(
        text(
            """
            UPDATE sidebar_menu_settings
            SET menu_config = :menu_config
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            """
        ),
        {
            "menu_key": clean_menu_key,
            "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key),
            "menu_config": json.dumps(menu_config, ensure_ascii=False),
        },
    )
    session.commit()

    return True, ""


PROCESS_FIELD_LAYOUT_KEYS_V1 = (
    "auto_fill",
    "state_after",
    "keep_order",
    "occupation",
    "row_size",
    "allow_negative",
    "use_entity_calendar",
    "form_width",
    "field_group",
    "message_purpose",
    "list_badge_rules",
)

LAYOUT_AUTO_FILL_BY_TYPE_V1 = {
    "nome": AUTO_FILL_LOGGED_USER_V1,
    "number": AUTO_FILL_LOGGED_ENTITY_V1,
    "list": AUTO_FILL_INHERITED_V1,
}


def _sync_list_column_v1(
    menu_config: dict[str, Any],
    menu_key: str,
    fields: list[dict[str, Any]],
    field_key: str,
    show: bool,
) -> None:
    """Exibir na lista: liga/desliga o campo nas colunas da lista (process_list_config.columns).

    Parte das colunas em vigor (configuradas ou as do padrao) e so grava quando muda; a ordem das
    colunas segue a ordem dos campos na configuracao. O Estado continua automatico.
    """
    from appgenesis.dynamic_process_layout import resolve_dynamic_process_layout_config

    visible_rows = existing_visible_raw_rows(menu_config)
    layout_config = resolve_dynamic_process_layout_config(
        menu_key,
        menu_config=menu_config,
        visible_field_rows=visible_rows,
        field_options=fields,
    )
    if not layout_config.get("is_list_process"):
        return
    current_keys = [
        str(column.get("field_key") or "").strip().lower()
        for column in layout_config.get("list_columns") or []
        if str(column.get("source_kind") or "") == "field" and column.get("field_key")
    ]
    if (field_key in current_keys) == show:
        return
    wanted = set(current_keys) - {field_key} | ({field_key} if show else set())
    field_order = [str(row.get("field_key") or "").strip().lower() for row in visible_rows] + [
        str(item.get("key") or "").strip().lower() for item in fields
    ]
    ordered_keys = [key for key in dict.fromkeys(field_order) if key in wanted]
    list_config = dict(menu_config.get("process_list_config") or {})
    existing_by_key = {
        str(column.get("field_key") or "").strip().lower(): column
        for column in (list_config.get("columns") or [])
        if isinstance(column, dict)
    }
    list_config["columns"] = [
        existing_by_key.get(key) or {"field_key": key, "source_kind": "field"} for key in ordered_keys
    ]
    menu_config["process_list_config"] = list_config
    menu_config.pop("process_list_columns", None)


def update_sidebar_menu_additional_field_layout_v1(
    session: Session,
    menu_key: str,
    field_key: str,
    layout: dict[str, Any],
) -> tuple[bool, str]:
    """Grava as opcoes de layout de um campo (Configuracao dos campos). Demais campos ficam intactos."""
    clean_menu_key = _resolve_legacy_menu_alias(menu_key)
    if not clean_menu_key or not _menu_exists(session, clean_menu_key):
        return False, "Menu não encontrado."
    if clean_menu_key in SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS:
        return False, "Este processo não permite alterar o layout dos campos."

    raw_config = session.execute(
        text(
            """
            SELECT menu_config
            FROM sidebar_menu_settings
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            LIMIT 1
            """
        ),
        {"menu_key": clean_menu_key, "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key)},
    ).scalar_one_or_none()

    menu_config: dict[str, Any] = {}
    if isinstance(raw_config, str) and raw_config.strip():
        try:
            parsed_config = json.loads(raw_config)
            if isinstance(parsed_config, dict):
                menu_config = parsed_config
        except json.JSONDecodeError:
            menu_config = {}

    fields = normalize_menu_process_additional_fields(menu_config.get("additional_fields"))
    clean_field_key = str(field_key or "").strip().lower()
    target = next((f for f in fields if str(f.get("key") or "").lower() == clean_field_key), None)
    if target is None:
        return False, "Campo não encontrado."

    target_type = str(target.get("field_type") or "").strip().lower()

    # "state_after" so muda quando o layout o envia; sem a chave (editor sem o checkbox) preserva o gravado.
    if "state_after" in layout:
        if layout.get("state_after"):
            # Um unico campo ancora o Estado.
            for item in fields:
                item.pop("state_after", None)
            target["state_after"] = True
        else:
            target.pop("state_after", None)

    # Dados antigos (full_width / line_alone) passam a ser so "occupation".
    target.pop("full_width", None)
    target.pop("line_alone", None)
    occupation = str(layout.get("occupation") or "normal").strip().lower()
    if occupation in ("full", "alone", "multiply"):
        target["occupation"] = occupation
    elif target_type == "longtext":
        target["occupation"] = "normal"
    else:
        target.pop("occupation", None)

    # Ocupacao da linha (Linha N) so vale com Ocupacao no formulario = Padrao; senao sobrepoe a configuracao.
    row_size = _normalize_row_size_v1({"row_size": layout.get("row_size")}, target_type)
    if row_size and target.get("occupation") in ("full", "alone", "multiply"):
        return False, "Campo com Linha inteira ou Linha sozinha não pode ter Ocupação da linha. Escolha Padrão em Ocupação no formulário."
    if row_size:
        target["row_size"] = row_size
    else:
        target.pop("row_size", None)

    if target_type == "flag" and layout.get("keep_order"):
        target["keep_order"] = True
    else:
        target.pop("keep_order", None)

    if target_type == "number" and layout.get("allow_negative"):
        target["allow_negative"] = True
    else:
        target.pop("allow_negative", None)

    # Data: segue o calendario de dias de trabalho da entidade (Dados da empresa).
    if target_type == "date" and layout.get("use_entity_calendar"):
        target["use_entity_calendar"] = True
    else:
        target.pop("use_entity_calendar", None)

    # Grupo (dentro da aba): so aceita um campo do tipo Grupo deste processo.
    if "field_group" in layout:
        group_keys = {
            str(item.get("key") or "").strip().lower()
            for item in fields
            if str(item.get("field_type") or "").strip().lower() == "group"
        }
        clean_group = str(layout.get("field_group") or "").strip().lower()
        if clean_group and clean_group in group_keys and target_type not in {"header", "group"}:
            target["field_group"] = clean_group
        else:
            target.pop("field_group", None)

    if "list_column" in layout and target_type not in {"header", "group"}:
        _sync_list_column_v1(menu_config, clean_menu_key, fields, clean_field_key, bool(layout.get("list_column")))

    # Badge na lista: so campos lista; sem regras o campo volta a texto simples.
    if target_type == "list" and "list_badge_rules" in layout:
        badge_rules = normalize_list_badge_rules_v1(layout.get("list_badge_rules"))
        if badge_rules:
            target["list_badge_rules"] = badge_rules
        else:
            target.pop("list_badge_rules", None)
    elif target_type != "list":
        target.pop("list_badge_rules", None)

    raw_auto_fill = str(layout.get("auto_fill") or "").strip().lower()
    if raw_auto_fill and raw_auto_fill == LAYOUT_AUTO_FILL_BY_TYPE_V1.get(target_type):
        target["auto_fill"] = raw_auto_fill
    else:
        target.pop("auto_fill", None)

    # Cabecalho de cada campo: process_visible_field_rows (gravado em Configuracao dos campos).
    header_map = {
        str(row.get("field_key") or "").strip().lower(): str(row.get("header_key") or "").strip().lower()
        for row in existing_visible_raw_rows(menu_config)
    } or (menu_config.get("process_visible_field_header_map") or {})
    if "message_purpose" in layout:
        from appgenesis.services.message_purposes import assign_text_purpose

        error = assign_text_purpose(clean_menu_key, fields, header_map, target, layout["message_purpose"])
        if error:
            return False, error
    field_label = str(target.get("label") or clean_field_key).strip() or clean_field_key
    if occupation == "multiply":
        # Grupo Multiplicar: o proprio campo + campos extra escolhidos (mesmo cabecalho).
        extra_keys = [
            str(raw_key or "").strip().lower()
            for raw_key in (layout.get("multiply_group_fields") or [])
            if str(raw_key or "").strip().lower() != clean_field_key
        ]
        group_keys = [clean_field_key, *dict.fromkeys(extra_keys)]
        group_error = validate_multiply_group_v1(group_keys, header_map)
        if group_error:
            return False, group_error
        # Cargos do departamento dependem da linha: precisam do departamento (1.o) e do cargo (2.o) antes.
        # Sozinho e permitido: marca-se Multiplicar no campo antes de o juntar ao grupo.
        contract_keys, positions_key = split_department_rule_keys(group_keys, fields)
        if positions_key and contract_keys and group_keys.index(positions_key) < 2:
            return False, "O campo com a fonte Cargos do departamento tem de ficar depois do departamento e do cargo no grupo Multiplicar."
        # So entram no grupo campos que tambem tem Ocupacao no formulario = Multiplicar.
        occupation_by_key = {
            str(f.get("key") or "").strip().lower(): str(f.get("occupation") or "").strip().lower() for f in fields
        }
        if any(occupation_by_key.get(key) != "multiply" for key in extra_keys):
            return False, "Só pode juntar ao grupo campos com Ocupação no formulário = Multiplicar."
        # Campo de quantidade (opcional): numero fora do grupo manda no numero de linhas.
        quantity_key = None
        if "multiply_quantity_field" in layout:
            quantity_key = str(layout.get("multiply_quantity_field") or "").strip().lower()
            number_keys = {
                str(f.get("key") or "").strip().lower()
                for f in fields
                if str(f.get("field_type") or "").strip().lower() == "number"
            }
            if quantity_key and (quantity_key not in number_keys or quantity_key in group_keys):
                return False, "Campo de quantidade inválido: escolha um campo numérico fora do grupo."
        # Somente leitura (ex.: Departamento + Cargo de Contactos): o grupo tem de ter 2 campos (departamento, cargo).
        # Fonte Contactos (entity_department_memberships): 1.o campo = departamento, 2.o = cargo (so leitura),
        # 3.o = disponibilidade e 4.o = ligacao de escala (editaveis pela propria pessoa, se nao marcados so leitura).
        read_only_source: str | None = None
        read_only_fields: list[str] | None = None
        if "multiply_read_only" in layout:
            read_only_source = (
                READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS if layout.get("multiply_read_only") else ""
            )
        if "multiply_readonly_fields" in layout:
            marked = {str(k or "").strip().lower() for k in (layout.get("multiply_readonly_fields") or [])}
            read_only_fields = [k for k in group_keys if k in marked]
        if read_only_source:
            if not 2 <= len(contract_keys) <= 4:
                return False, "Fonte Contactos: o grupo Multiplicar tem de ter de 2 a 4 campos (departamento, cargo, disponibilidade, ligação)."
            # Departamento (campo dono) e cargo sao sempre so leitura: so o lider edita em Contactos.
            forced_readonly = [group_keys[0], group_keys[1], positions_key]
            read_only_fields = [k for k in group_keys if k in set(read_only_fields or []) or k in forced_readonly]
        # Chave unica: a combinacao dos campos marcados nao se repete entre linhas do grupo.
        unique_fields: list[str] | None = None
        if "multiply_unique_fields" in layout:
            marked_unique = {str(k or "").strip().lower() for k in (layout.get("multiply_unique_fields") or [])}
            unique_fields = [k for k in group_keys if k in marked_unique]
        # Campo que passa a fazer parte deste grupo deixa de ter regra propria (evita bloco duplicado).
        for extra_key in extra_keys:
            _sync_multiply_group_rule_v1(menu_config, extra_key, extra_key, [extra_key], False, "")
        _sync_multiply_group_rule_v1(
            menu_config,
            clean_field_key,
            field_label,
            group_keys,
            True,
            str(header_map.get(clean_field_key) or ""),
            quantity_key,
            read_only_source,
            read_only_fields,
            unique_fields,
        )
    else:
        _sync_multiply_group_rule_v1(menu_config, clean_field_key, field_label, [clean_field_key], False, "")
    menu_config = _rebuild_menu_process_hierarchy_from_additional_fields_v1(menu_config, fields)

    session.execute(
        text(
            """
            UPDATE sidebar_menu_settings
            SET menu_config = :menu_config
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            """
        ),
        {
            "menu_key": clean_menu_key,
            "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key),
            "menu_config": json.dumps(menu_config, ensure_ascii=False),
        },
    )
    session.commit()
    return True, ""


MULTIPLY_QUANTITY_RULE_PREFIX_V1 = "mult_"
CONDITION_MODE_PADRAO_V1 = "padrao"
CONDITION_MODE_MULTIPLY_UNIQUE_V1 = "multiply_unique"
# Regra criada pela CONDICAO (Multiplicar com opcoes unicas); o maximo real e o numero de opcoes da lista.
CONDITION_RULE_MAX_ITEMS_V1 = 50


def _sync_condition_quantity_rules_v1(
    menu_config: dict[str, Any],
    normalized_fields: list[dict[str, Any]],
    field_header_map: dict[str, str],
) -> None:
    """Campo CONDICAO = Multiplicar com opcoes unicas vira regra mult_<alvo> (mode multiply_unique).
    Regras de condicao antigas sao removidas antes; regras de ocupacao e Campos Quantidade ficam intactas."""
    fields_by_key = {
        str(item.get("key") or "").strip().lower(): item
        for item in normalized_fields
        if str(item.get("key") or "").strip()
    }
    # Campo oculto (condicao) nao tem cabecalho na visao: usa o cabecalho anterior na ordem dos campos.
    header_by_field: dict[str, str] = {}
    current_header = ""
    for item in normalized_fields:
        item_key = str(item.get("key") or "").strip().lower()
        if not item_key:
            continue
        if str(item.get("field_type") or "").strip().lower() == "header":
            current_header = item_key
            continue
        header_by_field[item_key] = current_header

    wanted: dict[str, dict[str, Any]] = {}
    for condition_field in normalized_fields:
        if not condition_field.get("is_process_condition"):
            continue
        if condition_field.get("condition_mode") != CONDITION_MODE_MULTIPLY_UNIQUE_V1:
            continue
        # Alvo e sempre o proprio campo lista (sem campo afetado).
        target_key = str(condition_field.get("key") or "").strip().lower()
        target = fields_by_key.get(target_key)
        if not target or target.get("field_type") != "list":
            continue
        rule_key = MULTIPLY_QUANTITY_RULE_PREFIX_V1 + target_key
        wanted[rule_key] = {
            "key": rule_key,
            "label": str(target.get("label") or target_key).strip() or target_key,
            "mode": CONDITION_MODE_MULTIPLY_UNIQUE_V1,
            "quantity_field_key": "",
            "repeated_field_keys": [target_key],
            "header_key": str(
                field_header_map.get(target_key)
                or header_by_field.get(target_key)
                or ""
            ).strip().lower(),
            "max_items": CONDITION_RULE_MAX_ITEMS_V1,
            "item_label": str(target.get("label") or target_key).strip() or target_key,
        }

    rules = [
        rule for rule in (menu_config.get("process_quantity_fields") or [])
        if isinstance(rule, dict)
        and str(rule.get("mode") or "") != CONDITION_MODE_MULTIPLY_UNIQUE_V1
        and str(rule.get("key") or "") not in wanted
    ]
    rules.extend(wanted.values())
    menu_config["process_quantity_fields"] = rules


MULTIPLY_FREE_MAX_ITEMS_V1 = 10


def validate_multiply_group_v1(
    field_keys: list[str],
    field_header_map: dict[str, str],
) -> str:
    """Grupo Multiplicar (spec docs/specs/multiplicar-unificado-v1.md): campos do mesmo cabecalho.
    Devolve mensagem de erro ou "" se valido."""
    clean_keys = [str(key or "").strip().lower() for key in field_keys if str(key or "").strip()]
    if not clean_keys:
        return "Escolha pelo menos um campo para Multiplicar."
    if len(set(clean_keys)) != len(clean_keys):
        return "Campo repetido no grupo Multiplicar."
    headers = {str(field_header_map.get(key) or "").strip().lower() for key in clean_keys}
    if "" in headers or len(headers) != 1:
        return "Campos do grupo Multiplicar devem ter o mesmo cabeçalho."
    return ""


def resolve_multiply_group_rule_key_v1(rules: Any, owner_key: Any) -> str:
    """Chave da regra do grupo Multiplicar de um campo: mult_<campo>; sem ela, a regra Multiplicar
    ja gravada cujo 1.o campo e este (regra antiga com outra chave, ex.: Departamento de Contactos)."""
    clean_owner = str(owner_key or "").strip().lower()
    default_key = MULTIPLY_QUANTITY_RULE_PREFIX_V1 + clean_owner
    multiply_rules = [
        rule for rule in (rules or [])
        if isinstance(rule, dict) and str(rule.get("mode") or "") == "multiply"
    ]
    if any(str(rule.get("key") or "") == default_key for rule in multiply_rules):
        return default_key
    for rule in multiply_rules:
        repeated = [str(k or "").strip().lower() for k in (rule.get("repeated_field_keys") or [])]
        if repeated and repeated[0] == clean_owner and str(rule.get("key") or "").strip():
            return str(rule.get("key") or "").strip()
    return default_key


def _sync_multiply_group_rule_v1(
    menu_config: dict[str, Any],
    group_key: str,
    group_label: str,
    field_keys: list[str],
    enabled: bool,
    header_key: str,
    quantity_field_key: str | None = None,
    read_only_source: str | None = None,
    read_only_fields: list[str] | None = None,
    unique_fields: list[str] | None = None,
) -> None:
    """Grupo Multiplicar (modo livre) vira regra interna mult_<group_key>, repete todos os campos do grupo.
    Regra antiga do grupo e sempre removida antes; Campos Quantidade manuais (qty_*) ficam intactos."""
    clean_group_key = str(group_key or "").strip().lower()
    rule_key = resolve_multiply_group_rule_key_v1(menu_config.get("process_quantity_fields"), clean_group_key)
    if quantity_field_key is None:
        # Quem nao envia o campo de quantidade preserva a ligacao gravada.
        quantity_field_key = next(
            (
                str(rule.get("quantity_field_key") or "")
                for rule in (menu_config.get("process_quantity_fields") or [])
                if isinstance(rule, dict) and str(rule.get("key") or "") == rule_key
            ),
            "",
        )
    if read_only_source is None:
        # Quem nao envia a opcao Somente leitura preserva a gravada.
        read_only_source = next(
            (
                str(rule.get("read_only_source") or "")
                for rule in (menu_config.get("process_quantity_fields") or [])
                if isinstance(rule, dict) and str(rule.get("key") or "") == rule_key
            ),
            "",
        )
    if unique_fields is None:
        # Quem nao envia a Chave unica preserva a gravada.
        unique_fields = next(
            (
                list(rule.get("unique_fields") or [])
                for rule in (menu_config.get("process_quantity_fields") or [])
                if isinstance(rule, dict) and str(rule.get("key") or "") == rule_key
            ),
            [],
        )
    previous_rule = next(
        (
            rule for rule in (menu_config.get("process_quantity_fields") or [])
            if isinstance(rule, dict) and str(rule.get("key") or "") == rule_key
        ),
        {},
    )
    rules = [
        rule for rule in (menu_config.get("process_quantity_fields") or [])
        if isinstance(rule, dict) and str(rule.get("key") or "") != rule_key
    ]
    clean_fields = [str(key or "").strip().lower() for key in field_keys if str(key or "").strip()]
    if enabled and clean_group_key and clean_fields:
        label = str(group_label or clean_group_key).strip() or clean_group_key
        rules.append(
            {
                "key": rule_key,
                "label": label,
                "mode": "multiply",
                "quantity_field_key": quantity_field_key,
                "repeated_field_keys": clean_fields,
                "header_key": str(header_key or "").strip().lower(),
                "max_items": MULTIPLY_FREE_MAX_ITEMS_V1,
                "item_label": label,
                "read_only_source": str(read_only_source or ""),
                # Sem campo no pedido (config antiga): todo o grupo Contactos e so leitura.
                "read_only_fields": (
                    list(read_only_fields)
                    if read_only_fields is not None
                    else (clean_fields if read_only_source else [])
                ),
                "unique_fields": [key for key in clean_fields if key in set(unique_fields)],
                # Opcoes da escala (Equipa): o editor nao as envia, por isso mantem-se as gravadas.
                **normalize_scale_rule_options(previous_rule, clean_fields),
            }
        )
    menu_config["process_quantity_fields"] = rules


def _sync_multiply_quantity_rule_v1(
    menu_config: dict[str, Any],
    field: dict[str, Any],
    enabled: bool,
    header_key: str,
) -> None:
    """Campo com Ocupacao = Multiplicar: grupo de um campo (compatibilidade)."""
    field_key = str(field.get("key") or "").strip().lower()
    field_label = str(field.get("label") or field_key).strip() or field_key
    _sync_multiply_group_rule_v1(
        menu_config,
        field_key,
        field_label,
        [field_key],
        enabled,
        header_key,
    )


def _normalize_process_list_key_v8(raw_key: Any) -> str:
    return _normalize_process_list_key_v8_cached(str(raw_key or ""))


@lru_cache(maxsize=8192)
def _normalize_process_list_key_v8_cached(raw_key: str) -> str:
    clean_value = raw_key.strip().lower()
    clean_value = (
        unicodedata.normalize("NFKD", clean_value)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    clean_value = re.sub(r"[^a-z0-9_]+", "_", clean_value)
    clean_value = re.sub(r"_+", "_", clean_value).strip("_")
    return clean_value


def _normalize_additional_field_list_source_type_v1(raw_value: Any) -> str:
    clean_value = str(raw_value or "").strip().lower()
    if clean_value in {"automatic", "field_list", "own_record", "active_menus", "active_sessions", "automatic_sessions", "active_departments", "user_departments", "department_members", "department_roles", "profile_menu_tabs"}:
        return clean_value
    return "manual"


def _normalize_additional_field_source_key_v1(raw_value: Any) -> str:
    return _normalize_menu_key(raw_value)


def _normalize_row_fields_v1(raw_row_fields: Any) -> list[dict[str, Any]]:
    # Campos de cada linha de um campo "rows" (ex.: Musica + Tom).
    if not isinstance(raw_row_fields, list):
        return []
    row_fields: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_field in raw_row_fields:
        if not isinstance(raw_field, dict):
            continue
        key = str(raw_field.get("key") or "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        row_field: dict[str, Any] = {
            "key": key,
            "label": str(raw_field.get("label") or key).strip() or key,
            "required": bool(raw_field.get("required")),
        }
        options_menu_key = str(raw_field.get("options_menu_key") or "").strip().lower()
        options_field_key = str(raw_field.get("options_field_key") or "").strip().lower()
        if options_menu_key and options_field_key:
            row_field["options_menu_key"] = options_menu_key
            row_field["options_field_key"] = options_field_key
            options_extra_key = str(raw_field.get("options_extra_field_key") or "").strip().lower()
            if options_extra_key:
                row_field["options_extra_field_key"] = options_extra_key
        options_url_key = str(raw_field.get("options_url_field_key") or "").strip().lower()
        if options_menu_key and options_url_key:
            row_field["options_url_field_key"] = options_url_key
        options_lyrics_key = str(raw_field.get("options_lyrics_field_key") or "").strip().lower()
        if options_menu_key and options_lyrics_key:
            row_field["options_lyrics_field_key"] = options_lyrics_key
        link_button_from = str(raw_field.get("link_button_from") or "").strip().lower()
        if link_button_from:
            row_field["link_button_from"] = link_button_from
        lyrics_button_from = str(raw_field.get("lyrics_button_from") or "").strip().lower()
        if lyrics_button_from:
            row_field["lyrics_button_from"] = lyrics_button_from
        autofill_from = str(raw_field.get("autofill_from") or "").strip().lower()
        if raw_field.get("readonly"):
            row_field["readonly"] = True
        if autofill_from:
            row_field["autofill_from"] = autofill_from
        row_fields.append(row_field)
    return row_fields


def _normalize_conditional_field_rule_v1(raw_rule: Any) -> dict[str, str] | None:
    # Regra "so quando o campo X tem o valor Y" (editable_when / required_when).
    if not isinstance(raw_rule, dict):
        return None
    trigger_field = str(raw_rule.get("trigger_field") or "").strip().lower()
    trigger_value = str(raw_rule.get("trigger_value") or "").strip()
    operator = str(raw_rule.get("operator") or "equals").strip().lower()
    if operator not in {"equals", "is_not_empty"}:
        operator = "equals"
    if not trigger_field or (operator == "equals" and not trigger_value):
        return None
    return {"trigger_field": trigger_field, "trigger_value": trigger_value, "operator": operator}


LIST_BADGE_COLORS_V1 = ("amarelo", "verde", "vermelho", "cinza", "azul")
LIST_BADGE_OPERATORS_V1 = ("equals", "not_equals")
LIST_BADGE_MAX_RULES_V1 = 10


def normalize_list_badge_rules_v1(raw_rules: Any) -> list[dict[str, str]]:
    """Regras de badge de um campo lista: {operator: equals|not_equals, value, color}. Invalidas sao descartadas."""
    if isinstance(raw_rules, str):
        try:
            raw_rules = json.loads(raw_rules or "[]")
        except json.JSONDecodeError:
            return []
    if not isinstance(raw_rules, list):
        return []
    rules: list[dict[str, str]] = []
    for raw_rule in raw_rules:
        if not isinstance(raw_rule, dict):
            continue
        operator = str(raw_rule.get("operator") or "").strip().lower()
        value = str(raw_rule.get("value") or "").strip()
        color = str(raw_rule.get("color") or "").strip().lower()
        if operator not in LIST_BADGE_OPERATORS_V1 or not value or color not in LIST_BADGE_COLORS_V1:
            continue
        rule = {"operator": operator, "value": value, "color": color}
        # Condicao opcional: a regra so vale nos registos em que o campo indicado tem o valor indicado.
        cond_key = str(raw_rule.get("condition_field_key") or "").strip().lower()
        cond_value = str(raw_rule.get("condition_value") or "").strip()
        if cond_key and cond_value:
            rule["condition_field_key"] = cond_key
            rule["condition_value"] = cond_value
            rule["condition_field_type"] = str(raw_rule.get("condition_field_type") or "").strip().lower()
            rule["condition_field_label"] = str(raw_rule.get("condition_field_label") or cond_key).strip()[:200]
        rules.append(rule)
    return rules[:LIST_BADGE_MAX_RULES_V1]


def normalize_menu_process_additional_fields(raw_fields: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_fields, (list, tuple, set)):
        return []

    normalized: list[dict[str, Any]] = []
    seen_labels_by_group: dict[str, set[tuple[str, str]]] = {"header": set(), "group": set(), "field": set()}
    seen_keys: set[str] = set()
    label_groups: dict[str, set[str]] = {}

    for raw_item in raw_fields:
        if isinstance(raw_item, dict):
            item_label = _normalize_additional_field_label(raw_item.get("label"))
            item_type = _normalize_additional_field_type(
                raw_item.get("field_type", raw_item.get("type"))
            )
        else:
            item_label = _normalize_additional_field_label(raw_item)
            item_type = ADDITIONAL_FIELD_DEFAULT_TYPE

        if not item_label:
            continue

        label_groups.setdefault(item_label.lower(), set()).add(
            _get_additional_field_group_key_v1(item_type)
        )

    active_header_duplicate_scope = ""
    for raw_item in raw_fields:
        item_label = ""
        item_key = ""
        item_type = ADDITIONAL_FIELD_DEFAULT_TYPE
        item_size: int | None = None
        item_is_required = False
        item_list_key = ""
        item_list_source_type = "manual"
        item_manual_list_key = ""
        item_manual_list_items: list[str] = []
        item_manual_list_items_csv = ""
        item_automatic_source_process_key = ""
        item_automatic_source_section_key = ""
        item_automatic_source_field_key = ""
        item_automatic_only_active = False
        item_header_key = ""

        if isinstance(raw_item, dict):
            item_label = _normalize_additional_field_label(raw_item.get("label"))
            item_key = _normalize_custom_field_key(str(raw_item.get("key") or ""))
            item_type = _normalize_additional_field_type(
                raw_item.get("field_type", raw_item.get("type"))
            )
            raw_header_key = str(raw_item.get("header_key") or "").strip().lower()
            item_header_key = "__auto__" if raw_header_key in {"__auto__", "auto"} else _normalize_custom_field_key(raw_header_key)
            item_size = _normalize_additional_field_size(
                raw_item.get("size", raw_item.get("max_length")),
                item_type,
            )
            item_is_required = _normalize_additional_field_required(
                raw_item.get("is_required", raw_item.get("required"))
            )
            item_list_key = _normalize_process_list_key_v8(
                raw_item.get("list_key")
                or raw_item.get("listKey")
                or raw_item.get("process_list_key")
                or raw_item.get("processListKey")
            )
            item_manual_list_key = _normalize_process_list_key_v8(
                raw_item.get("manual_list_key")
                or raw_item.get("manualListKey")
                or item_list_key
            )
            item_automatic_source_process_key = (
                _normalize_additional_field_source_key_v1(
                    raw_item.get("automatic_source_process_key")
                    or raw_item.get("automaticSourceProcessKey")
                )
            )
            item_automatic_source_section_key = (
                _normalize_additional_field_source_key_v1(
                    raw_item.get("automatic_source_section_key")
                    or raw_item.get("automaticSourceSectionKey")
                )
            )
            item_automatic_source_field_key = _normalize_additional_field_source_key_v1(
                raw_item.get("automatic_source_field_key")
                or raw_item.get("automaticSourceFieldKey")
            )
            item_automatic_only_active = _normalize_additional_field_required(
                raw_item.get("automatic_only_active")
                or raw_item.get("automaticOnlyActive")
            )
            item_list_source_type = _normalize_additional_field_list_source_type_v1(
                raw_item.get("list_source_type")
                or raw_item.get("listSourceType")
                or (
                    "automatic"
                    if (
                        item_automatic_source_process_key
                        or item_automatic_source_section_key
                        or item_automatic_source_field_key
                    )
                    else "manual"
                )
            )
            raw_manual_items = (
                raw_item.get("manual_list_items")
                or raw_item.get("manualListItems")
                or raw_item.get("manual_list_items_csv")
                or raw_item.get("manualListItemsCsv")
            )
            if isinstance(raw_manual_items, str):
                raw_values = [v.strip() for v in raw_manual_items.split(",")]
            elif isinstance(raw_manual_items, (list, tuple)):
                raw_values = [str(v).strip() for v in raw_manual_items]
            else:
                raw_values = []
            _seen_items: set[str] = set()
            for _v in raw_values:
                if _v and _v.lower() not in _seen_items:
                    _seen_items.add(_v.lower())
                    item_manual_list_items.append(_v)
            item_manual_list_items_csv = ", ".join(item_manual_list_items)
        else:
            item_label = _normalize_additional_field_label(raw_item)
            item_type = ADDITIONAL_FIELD_DEFAULT_TYPE
            item_size = _normalize_additional_field_size(
                ADDITIONAL_FIELD_DEFAULT_SIZE,
                item_type,
            )
            item_is_required = False

        if not item_label:
            continue

        field_group_key = _get_additional_field_group_key_v1(item_type)
        normalized_label_key = item_label.lower()
        duplicate_scope = ""
        if field_group_key == "field":
            duplicate_scope = (
                item_header_key
                if item_header_key and item_header_key != "__auto__"
                else active_header_duplicate_scope
            )
        duplicate_identity = (normalized_label_key, duplicate_scope)

        if duplicate_identity in seen_labels_by_group[field_group_key]:
            continue

        seen_labels_by_group[field_group_key].add(duplicate_identity)

        candidate_key = item_key or (
            _build_group_scoped_custom_field_key(item_label, item_type)
            if len(label_groups.get(normalized_label_key, set())) > 1
            else _build_custom_field_key_from_label(item_label)
        )
        unique_key = candidate_key
        suffix_index = 2

        while unique_key in seen_keys:
            unique_key = f"{candidate_key}_{suffix_index}"
            suffix_index += 1

        seen_keys.add(unique_key)

        if item_type == "header":
            active_header_duplicate_scope = unique_key

        if item_type == "list":
            if not item_manual_list_key:
                item_manual_list_key = item_list_key
            if item_list_source_type == "manual" and not item_manual_list_key:
                item_manual_list_key = _normalize_process_list_key_v8(item_label)
            item_list_key = (
                item_manual_list_key if item_list_source_type == "manual" else ""
            )

        normalized_item: dict[str, Any] = {
            "key": unique_key,
            "label": item_label,
            "field_type": item_type,
            "is_required": bool(item_is_required and item_type not in {"header", "group"}),
        }
        if item_header_key and item_type not in {"header", "group"}:
            normalized_item["header_key"] = item_header_key

        if item_size is not None:
            normalized_item["size"] = item_size

        # Grupo (dentro da aba) a que o campo pertence; so campos de dados.
        if item_type == "longtext" and raw_item.get("message_purpose"):
            normalized_item["message_purpose"] = str(raw_item["message_purpose"]).strip().lower()
        field_group = str(raw_item.get("field_group") or "").strip().lower()
        if field_group and item_type not in {"header", "group"}:
            normalized_item["field_group"] = field_group

        add_button_label = str(raw_item.get("add_button_label") or "").strip()
        if add_button_label:
            normalized_item["add_button_label"] = add_button_label

        if item_type == "rows":
            normalized_item["row_fields"] = _normalize_row_fields_v1(raw_item.get("row_fields"))

        if str(raw_item.get("text_format") or "").strip().lower() == "sentence" and item_type in {"text", "nome", "longtext"}:
            normalized_item["text_format"] = "sentence"

        capitalize_words = [
            str(word).strip()
            for word in (raw_item.get("capitalize_words") or [])
            if str(word or "").strip()
        ]
        if capitalize_words and item_type in {"text", "nome", "longtext"}:
            normalized_item["capitalize_words"] = capitalize_words

        # Layout do formulario por campo: largura compacta e Estado logo depois deste campo.
        if str(raw_item.get("form_width") or "").strip().lower() == "compact":
            normalized_item["form_width"] = "compact"
        if raw_item.get("state_after") is True:
            normalized_item["state_after"] = True
        # Lista: regras que pintam o valor na lista como badge colorido (Configuracao dos campos).
        if item_type == "list":
            list_badge_rules = normalize_list_badge_rules_v1(raw_item.get("list_badge_rules"))
            if list_badge_rules:
                normalized_item["list_badge_rules"] = list_badge_rules
        # Ocupacao: normal | full (linha inteira) | alone (linha sozinha, quebra antes e depois).
        occupation = _normalize_occupation_v1(raw_item, item_type)
        # Texto longo grava sempre a ocupacao (senao "normal" voltaria a ser "linha sozinha").
        if occupation != "normal" or item_type == "longtext":
            normalized_item["occupation"] = occupation
        row_size = _normalize_row_size_v1(raw_item, item_type)
        if row_size and occupation == "normal":
            normalized_item["row_size"] = row_size
        # Numero: aceita valores negativos (padrao: nao aceita).
        if item_type == "number" and raw_item.get("allow_negative") is True:
            normalized_item["allow_negative"] = True
        # Data: so aceita datas nos dias de trabalho da entidade (padrao: sem limite).
        if item_type == "date" and raw_item.get("use_entity_calendar") is True:
            normalized_item["use_entity_calendar"] = True
        # Flag com keep_order: fica na posicao configurada (nao vai para o fim do formulario).
        if raw_item.get("keep_order") is True and item_type == "flag":
            normalized_item["keep_order"] = True
        # Icone ao lado do campo de texto que abre o endereco escrito nele (ex.: Musicas > Url).
        if raw_item.get("open_link") is True and item_type == "text":
            normalized_item["open_link"] = True

        # Campo preenchido com o nome do utilizador logado, so leitura (ex.: Ausencias > Nome do colaborador).
        if item_type == "nome" and str(raw_item.get("auto_fill") or "").strip().lower() == AUTO_FILL_LOGGED_USER_V1:
            normalized_item["auto_fill"] = AUTO_FILL_LOGGED_USER_V1
        # Numero: preenchido com o Nº da entidade logada.
        if item_type == "number" and str(raw_item.get("auto_fill") or "").strip().lower() == AUTO_FILL_LOGGED_ENTITY_V1:
            normalized_item["auto_fill"] = AUTO_FILL_LOGGED_ENTITY_V1
        if item_type == "list" and str(raw_item.get("auto_fill") or "").strip().lower() == AUTO_FILL_INHERITED_V1:
            normalized_item["auto_fill"] = AUTO_FILL_INHERITED_V1

        auto_number_rule = raw_item.get("auto_document_number")
        if isinstance(auto_number_rule, dict) and item_type == "text":
            auto_date_field = str(auto_number_rule.get("date_field") or "").strip().lower()
            if auto_date_field:
                auto_format = str(auto_number_rule.get("format") or "").strip().lower()
                normalized_item["auto_document_number"] = {
                    "prefix": str(auto_number_rule.get("prefix") or "")[:10],
                    "date_field": auto_date_field,
                    "format": auto_format if auto_format == "weekday" else "aammdd",
                }

        item_button_style = _normalize_additional_field_button_style_for_type(
            item_type, raw_item.get("button_style")
        )
        if item_button_style:
            normalized_item["button_style"] = item_button_style

        # Campo do administrador (Contactos) mostrado em Meus dados: so leitura nesse ecra.
        if raw_item.get("contactos_admin") is True:
            normalized_item["contactos_admin"] = True

        for conditional_key in ("editable_when", "required_when", "visible_when"):
            conditional_rule = _normalize_conditional_field_rule_v1(raw_item.get(conditional_key))
            if conditional_rule:
                normalized_item[conditional_key] = conditional_rule

        # CONDICAO do processo: campo de configuracao (nao aparece no formulario).
        if item_type == "list" and raw_item.get("is_process_condition") is True:
            condition_mode = str(raw_item.get("condition_mode") or "").strip().lower()
            normalized_item["is_process_condition"] = True
            normalized_item["condition_mode"] = (
                CONDITION_MODE_MULTIPLY_UNIQUE_V1
                if condition_mode == CONDITION_MODE_MULTIPLY_UNIQUE_V1
                else CONDITION_MODE_PADRAO_V1
            )
            normalized_item["condition_target_key"] = unique_key

        if item_type == "list":
            normalized_item["list_source_type"] = item_list_source_type
            normalized_item["manual_list_key"] = item_manual_list_key
            normalized_item["list_key"] = item_list_key
            if item_manual_list_items:
                normalized_item["manual_list_items"] = item_manual_list_items
                normalized_item["manual_list_items_csv"] = item_manual_list_items_csv
            if item_list_source_type in {
                "automatic",
                "field_list",
                "own_record",
                "profile_menu_tabs",
                "active_sessions",
                "automatic_sessions",
            }:
                normalized_item["automatic_source_process_key"] = (
                    item_automatic_source_process_key
                )
                normalized_item["automatic_source_section_key"] = (
                    item_automatic_source_section_key
                )
                normalized_item["automatic_source_field_key"] = (
                    item_automatic_source_field_key
                )
                if item_list_source_type == "automatic":
                    normalized_item["automatic_only_active"] = bool(
                        item_automatic_only_active
                    )

        normalized.append(normalized_item)

    if not normalized:
        return normalized

    # A ordem da lista é a ordem de exibição: cada campo pertence ao cabeçalho que o precede.
    return normalized


def existing_visible_raw_rows(menu_config: dict[str, Any]) -> list[dict[str, Any]]:
    raw_rows = menu_config.get("process_visible_field_rows")
    return [row for row in raw_rows if isinstance(row, dict)] if isinstance(raw_rows, list) else []
