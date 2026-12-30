"""Gravacao de Meus dados: a mesma para o site (handlers/personal.py) e para o app (mobile_profile.py).

O formulario enviado tem de vir completo: um campo visivel que falta conta como vazio e perde o valor.
Quem chama verifica antes a permissao "editar" em meu_perfil.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from appgenesis.menu_settings import (
    MENU_MEU_PERFIL_FIELD_LABELS,
    MENU_MEU_PERFIL_KEY,
    resolve_menu_key_alias,
)
from appgenesis.models import Member, MemberEntity, MemberEntityStatus, User
from appgenesis.services.contactos_view import is_contactos_admin_item
from appgenesis.services.entity_scoped_sync import (
    get_or_create_profile_entity_member,
    mirror_member_to_entity,
    resolve_profile_entity_id,
)
from appgenesis.services.process_field_rules import (
    _normalize_process_field_required,
    _normalize_process_quantity_rules,
)
from appgenesis.services.process_settings.hidden_data_purge import purge_hidden_process_data
from appgenesis.services.process_settings.multiply_link import (
    apply_multiply_quantity_link_v1,
    find_duplicate_unique_row_v1,
    multiply_quantity_blocked_message_v1,
    multiply_unique_duplicate_message_v1,
)
from appgenesis.services.profile import (
    build_menu_process_quantity_storage_key,
    filter_process_fields_by_hidden_targets,
    get_hidden_process_targets_from_rules,
    get_menu_process_quantity_repeated_field_keys,
    is_meu_perfil_builtin_duplicate_field,
    mirror_meu_perfil_custom_fields_to_member_columns,
    parse_menu_process_quantity_values,
    parse_optional_date_pt,
    read_entity_profile_fields,
    serialize_menu_process_quantity_values,
    write_entity_profile_fields,
)
from appgenesis.services.profile_photo import delete_profile_photo_file, save_profile_photo_upload


@dataclass(frozen=True)
class PersonalSaveResult:
    ok: bool
    message: str
    full_name: str = ""
    login_email: str = ""


def _refused(message: str) -> PersonalSaveResult:
    return PersonalSaveResult(False, message)


MEU_PERFIL_BUILTIN_DUPLICATE_LABELS = {
    **dict(MENU_MEU_PERFIL_FIELD_LABELS),
    "pais": "País",
}


# APPGENESIS_MEU_PERFIL_SUBSEQUENT_RULES_RESOLVER_V1_START
def _resolve_process_subsequent_rules_from_setting_v1(
    process_setting: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not isinstance(process_setting, dict):
        return []

    resolved_rules: list[dict[str, Any]] = []

    for storage_key in (
        "process_subsequent_fields",
        "subsequent_fields",
        "process_subsequent_rules",
    ):
        raw_rules = process_setting.get(storage_key)

        if not isinstance(raw_rules, list):
            continue

        for raw_rule in raw_rules:
            if isinstance(raw_rule, dict):
                resolved_rules.append(raw_rule)

    return resolved_rules


def _collect_process_quantity_items_from_form(
    submitted_form: Any,
    rule_key: str,
) -> list[dict[str, str]]:
    clean_rule_key = str(rule_key or "").strip().lower()
    if not clean_rule_key:
        return []

    prefix = f"process_quantity_field__{clean_rule_key}__"
    indexed_items: dict[int, dict[str, str]] = {}
    if hasattr(submitted_form, "multi_items"):
        raw_items = list(submitted_form.multi_items())
    else:
        raw_items = list((submitted_form or {}).items())

    for raw_name, raw_value in raw_items:
        clean_name = str(raw_name or "").strip().lower()
        if not clean_name.startswith(prefix):
            continue
        suffix = clean_name[len(prefix):]
        index_part, separator, field_key = suffix.partition("__")
        if not separator:
            continue
        try:
            item_index = int(index_part)
        except (TypeError, ValueError):
            continue
        clean_field_key = str(field_key or "").strip().lower()
        clean_field_value = str(raw_value or "").strip()
        if item_index < 0 or not clean_field_key or not clean_field_value:
            continue
        indexed_items.setdefault(item_index, {})[clean_field_key] = clean_field_value

    return [
        indexed_items[item_index]
        for item_index in sorted(indexed_items.keys())
        if indexed_items.get(item_index)
    ]


def _save_department_source_rule_v1(
    session,
    entity_member,
    quantity_rule: dict,
    submitted_form,
    hidden_targets: set[str] | frozenset[str] = frozenset(),
    fields: list | None = None,
) -> None:
    """Grupo Multiplicar com fonte Contactos: campos 3.o/4.o (disponibilidade, ligacao) editaveis pela pessoa.
    Departamento e cargo (1.o/2.o) e os campos marcados so leitura nunca entram no save.
    Campo oculto por Campos subsequentes (hidden_targets) mantem o valor gravado: limpar a ligacao
    alteraria tambem a linha da outra pessoa."""
    from appgenesis.services.department_memberships import save_department_row_preferences, split_department_rule_keys

    # Os cargos do departamento (atribuidos pelo lider) nunca entram: ficam fora do contrato 1.o a 4.o.
    repeated, _positions_key = split_department_rule_keys(
        [str(key or "").strip().lower() for key in quantity_rule.get("repeated_field_keys") or []], fields
    )
    readonly = set(quantity_rule.get("read_only_fields") or [])
    if repeated and repeated[0] in hidden_targets:
        return  # 1.o campo oculto = bloco todo oculto
    editable = [key for key in repeated[2:4] if key and key not in readonly and key not in hidden_targets]
    if not editable or entity_member is None:
        return
    rule_key = str(quantity_rule.get("key") or "").strip().lower()
    availability_key = repeated[2] if len(repeated) > 2 and repeated[2] in editable else ""
    link_key = repeated[3] if len(repeated) > 3 and repeated[3] in editable else ""
    rows: list[dict] = []
    for item in _resolve_submitted_process_quantity_items(submitted_form, rule_key):
        membership_text = str(item.get("membership_id") or "").strip()
        if not membership_text.isdigit():
            continue  # linha sem id de Contactos: nunca cria nem altera outra linha
        row: dict = {"membership_id": int(membership_text)}
        if availability_key:
            row["availability"] = str(item.get(availability_key) or "")
        if link_key:
            link_text = str(item.get(link_key) or "").strip()
            if link_text and not link_text.isdigit():
                continue  # ligacao tem de ser o id do membro (o nome nao e aceite)
            row["scale_link_entity_member_id"] = int(link_text) if link_text else None
        rows.append(row)
    if rows:
        save_department_row_preferences(
            session,
            entity_id=int(entity_member.entity_id),
            entity_member_id=int(entity_member.id),
            rows=rows,
        )


def _resolve_submitted_process_quantity_items(
    submitted_form: Any,
    rule_key: str,
) -> list[dict[str, str]]:
    clean_rule_key = str(rule_key or "").strip().lower()
    if not clean_rule_key:
        return []

    payload_field_name = f"process_quantity_payload__{clean_rule_key}"

    if hasattr(submitted_form, "getlist"):
        raw_payload_values = [
            str(raw_value or "").strip()
            for raw_value in submitted_form.getlist(payload_field_name)
        ]
    else:
        raw_payload_value = (
            submitted_form.get(payload_field_name)
            if hasattr(submitted_form, "get")
            else ""
        )
        raw_payload_values = [str(raw_payload_value or "").strip()]

    # APPGENESIS_MEU_PERFIL_QUANTITY_PAYLOAD_READER_V2_START
    # Pode existir mais de um input process_quantity_payload__<rule_key>.
    # Starlette FormData.get() pode apanhar o primeiro, que por vezes e "[]".
    # Por isso lemos todos os valores e usamos o ultimo payload preenchido valido.
    for raw_payload_value in reversed(raw_payload_values):
        if not raw_payload_value or raw_payload_value == "[]":
            continue

        parsed_quantity_items = parse_menu_process_quantity_values(raw_payload_value)

        if parsed_quantity_items:
            return parsed_quantity_items
    # APPGENESIS_MEU_PERFIL_QUANTITY_PAYLOAD_READER_V2_END

    collected_quantity_items = _collect_process_quantity_items_from_form(
        submitted_form,
        clean_rule_key,
    )

    if collected_quantity_items:
        return collected_quantity_items

    # Se o payload "[]" foi submetido explicitamente, isto significa que o utilizador
    # limpou a quantidade ou removeu todos os pares.
    if any(raw_payload_value == "[]" for raw_payload_value in raw_payload_values):
        return []

    return []


def save_personal_profile_v1(
    session: Session,
    *,
    user_id: int,
    entity_id: int | None,
    submitted_form: Any,
    menu_settings: list[dict[str, Any]],
) -> PersonalSaveResult:
    """Valida e grava Meus dados da pessoa na entidade. Uma recusa nao grava nada (a sessao fecha sem commit)."""
    # Aba que esta a ser gravada: so os obrigatorios dela sao exigidos.
    profile_section = str(submitted_form.get("profile_section") or "").strip().lower()
    clean_full_name = str(submitted_form.get("full_name") or "").strip()
    # Telefone internacional sem espacos (formato gravado): o componente envia "+351 9..".
    clean_primary_phone = str(submitted_form.get("primary_phone") or "").strip()
    if clean_primary_phone.startswith("+"):
        clean_primary_phone = "".join(clean_primary_phone.split())
    clean_login_email = str(submitted_form.get("login_email") or submitted_form.get("email") or "").strip().lower()
    clean_country = str(submitted_form.get("country") or "").strip()
    clean_birth_date = str(submitted_form.get("birth_date") or "").strip()
    whatsapp_notice_opt_in = str(submitted_form.get("whatsapp_notice_opt_in") or "").strip()

    if not clean_birth_date:
        return _refused("Data de nascimento é obrigatória.")
    try:
        parsed_birth_date = parse_optional_date_pt(clean_birth_date)
    except ValueError:
        return _refused("Data de nascimento inválida. Use o formato dd/mm/aaaa.")

    parsed_whatsapp_notice_opt_in = whatsapp_notice_opt_in == "1"

    if not clean_full_name:
        return _refused("Nome completo é obrigatório.")
    if not clean_primary_phone:
        return _refused("Telefone principal é obrigatório.")

    if not clean_login_email:
        return _refused("Email é obrigatório.")

    if "@" not in clean_login_email:
        return _refused("Email inválido.")

    member = session.execute(
        select(Member).join(User, User.member_id == Member.id).where(User.id == user_id)
    ).scalar_one_or_none()
    if member is None:
        return _refused("Membro associado ao utilizador não encontrado.")

    user_account = session.get(User, user_id)
    if user_account is None:
        return _refused("Conta de utilizador não encontrada.")

    scope_entity_id = resolve_profile_entity_id(session, int(member.id), entity_id)
    email_already_exists = None
    member_email_already_exists = None
    if scope_entity_id is not None:
        # Por entidade: o mesmo email em outra entidade nao conta como duplicado.
        email_already_exists = session.execute(
            select(User.id)
            .join(MemberEntity, MemberEntity.member_id == User.member_id)
            .where(
                func.lower(User.login_email) == clean_login_email,
                User.id != user_id,
                MemberEntity.entity_id == scope_entity_id,
                MemberEntity.status == MemberEntityStatus.ACTIVE.value,
            )
            .limit(1)
        ).scalar_one_or_none()
        member_email_already_exists = session.execute(
            select(Member.id)
            .join(MemberEntity, MemberEntity.member_id == Member.id)
            .where(
                func.lower(Member.email) == clean_login_email,
                Member.id != member.id,
                MemberEntity.entity_id == scope_entity_id,
                MemberEntity.status == MemberEntityStatus.ACTIVE.value,
            )
            .limit(1)
        ).scalar_one_or_none()

    if email_already_exists is not None or member_email_already_exists is not None:
        return _refused("Este email já está associado a outro utilizador.")

    meu_perfil_setting = next(
        (
            row
            for row in menu_settings
            if resolve_menu_key_alias(row.get("key")) == MENU_MEU_PERFIL_KEY
        ),
        None,
    )
    process_options = (meu_perfil_setting or {}).get("process_field_options", [])
    quantity_rules = _normalize_process_quantity_rules(
        (meu_perfil_setting or {}).get("process_quantity_fields")
    )
    quantity_repeated_field_keys = get_menu_process_quantity_repeated_field_keys(quantity_rules)
    option_keys = {
        str(item.get("key") or "").strip().lower()
        for item in process_options
        if str(item.get("key") or "").strip()
    }
    option_labels_by_key = {
        str(item.get("key") or "").strip().lower(): str(item.get("label") or "").strip()
        for item in process_options
        if str(item.get("key") or "").strip()
    }
    custom_field_meta: dict[str, dict[str, Any]] = {}
    for raw_item in (meu_perfil_setting or {}).get("process_additional_fields", []):
        clean_key = str(raw_item.get("key") or "").strip().lower()
        if not clean_key.startswith("custom_"):
            continue
        if clean_key not in option_keys:
            continue
        if is_meu_perfil_builtin_duplicate_field(
            clean_key,
            raw_item.get("label"),
            MEU_PERFIL_BUILTIN_DUPLICATE_LABELS,
        ):
            continue
        field_type = str(raw_item.get("field_type") or "text").strip().lower()
        # Tamanho so no que se escreve: uma opcao de lista mais comprida ficava cortada aos 30.
        has_size = field_type not in {"list", "date", "time", "flag", "header"}
        if field_type not in {"text", "number", "email", "phone", "date", "flag", "header"}:
            field_type = "text"
        size_value: int | None = None
        if has_size:
            try:
                parsed_size = int(str(raw_item.get("size") or "").strip())
            except (TypeError, ValueError):
                parsed_size = 30
            size_value = max(1, min(parsed_size, 255))
        is_required = _normalize_process_field_required(
            raw_item.get("is_required", raw_item.get("required"))
        )
        if field_type == "header":
            is_required = False
        custom_field_meta[clean_key] = {
            "field_type": field_type,
            "size": size_value,
            "is_required": is_required,
        }
    visible_field_section_map: dict[str, str] = {}
    for raw_row in (meu_perfil_setting or {}).get("process_visible_field_rows", []):
        if not isinstance(raw_row, dict):
            continue
        field_key = str(raw_row.get("field_key") or "").strip().lower()
        if not field_key:
            continue
        visible_field_section_map[field_key] = str(raw_row.get("header_key") or "").strip().lower()
    # Campos do administrador (Contactos) sao so exibicao aqui: nunca gravados por Meus dados.
    contactos_admin_keys = {
        str(item.get("key") or "").strip().lower()
        for item in (meu_perfil_setting or {}).get("process_additional_fields", [])
        if is_contactos_admin_item(item)
    }
    visible_custom_keys = [
        clean_key
        for clean_key in (
            str(raw_key or "").strip().lower()
            for raw_key in (meu_perfil_setting or {}).get("process_visible_fields", [])
        )
        if clean_key.startswith("custom_")
        and clean_key in option_keys
        and clean_key in custom_field_meta
        and clean_key not in contactos_admin_keys
        and clean_key not in quantity_repeated_field_keys
        and str((custom_field_meta.get(clean_key) or {}).get("field_type") or "") != "header"
    ]
    current_meu_perfil_values: dict[str, str] = {
        "nome": clean_full_name,
        "telefone": clean_primary_phone,
        "email": clean_login_email,
        "pais": clean_country,
        "data_nascimento": clean_birth_date,
        "autorizacao_whatsapp": "1" if parsed_whatsapp_notice_opt_in else "0",
    }
    for custom_key in visible_custom_keys:
        field_name = f"custom_field__{custom_key}"
        field_meta = custom_field_meta.get(custom_key) or {}
        field_type = str(field_meta.get("field_type") or "text").strip().lower()
        if field_type == "flag":
            current_meu_perfil_values[custom_key] = (
                "1" if str(submitted_form.get(field_name) or "").strip() == "1" else "0"
            )
            continue
        if hasattr(submitted_form, "getlist"):
            raw_submitted_values = submitted_form.getlist(field_name)
        else:
            raw_submitted_values = [submitted_form.get(field_name)]
        submitted_values = [
            str(raw_value or "").strip()
            for raw_value in raw_submitted_values
        ]
        clean_values = [value for value in submitted_values if value]
        current_meu_perfil_values[custom_key] = ", ".join(clean_values)
    meu_perfil_subsequent_rules = _resolve_process_subsequent_rules_from_setting_v1(
        meu_perfil_setting
    )
    hidden_meu_perfil_targets = get_hidden_process_targets_from_rules(
        meu_perfil_subsequent_rules,
        current_meu_perfil_values,
    )
    visible_custom_keys_set = set(visible_custom_keys)
    active_custom_keys = filter_process_fields_by_hidden_targets(
        visible_custom_keys,
        hidden_meu_perfil_targets,
        visible_field_section_map,
    )
    active_custom_keys_set = set(active_custom_keys)

    # Fonte unica: a pessoa NA entidade da sessao (entity_members). A linha global members nao e
    # lida nem gravada para estes campos: pode ter dados (ex.: agregado) de outra entidade.
    write_entity_member = get_or_create_profile_entity_member(
        session, member, entity_id
    )
    if write_entity_member is None:
        return _refused("Sem entidade associada ao utilizador.")
    existing_profile_fields = read_entity_profile_fields(write_entity_member)
    existing_custom_fields = {
        key: value
        for key, value in existing_profile_fields.items()
        if key.startswith("custom_")
    }
    updated_custom_fields = {
        key: value
        for key, value in existing_custom_fields.items()
        if key not in visible_custom_keys_set
    }
    existing_quantity_values = {
        key: value
        for key, value in existing_profile_fields.items()
        if key.startswith(f"quantity__{MENU_MEU_PERFIL_KEY}__")
    }
    updated_quantity_values = {
        key: value
        for key, value in existing_quantity_values.items()
    }
    missing_required_custom_labels: list[str] = []
    for custom_key in active_custom_keys:
        field_name = f"custom_field__{custom_key}"
        field_meta = custom_field_meta.get(custom_key) or {}
        field_type = str(field_meta.get("field_type") or "text").strip().lower()
        field_size = field_meta.get("size")
        field_required = bool(field_meta.get("is_required"))
        if field_type == "flag":
            updated_custom_fields[custom_key] = "1" if str(submitted_form.get(field_name) or "").strip() == "1" else "0"
            continue

        if hasattr(submitted_form, "getlist"):
            raw_submitted_values = submitted_form.getlist(field_name)
        else:
            raw_submitted_values = [submitted_form.get(field_name)]
        submitted_values = [
            str(raw_value or "").strip()
            for raw_value in raw_submitted_values
        ]
        clean_values = [value for value in submitted_values if value]
        if isinstance(field_size, int) and field_size > 0:
            clean_values = [value[:field_size] for value in clean_values]
        clean_custom_value = ", ".join(clean_values)
        # Obrigatorios validam so a aba que esta a ser gravada (profile_section), nao as outras abas.
        in_saved_section = not profile_section or visible_field_section_map.get(custom_key, "") == profile_section
        if field_required and not clean_custom_value and in_saved_section:
            field_label = option_labels_by_key.get(custom_key) or custom_key
            if field_label not in missing_required_custom_labels:
                missing_required_custom_labels.append(field_label)
            continue
        if clean_custom_value:
            updated_custom_fields[custom_key] = clean_custom_value

    # APPGENESIS_MEU_PERFIL_CLEAR_HIDDEN_SUBSEQUENT_VALUES_V1_START
    # Quando um campo fica oculto por regra de Campos Subsequentes,
    # o valor antigo deve ser removido para não apresentar informação incorreta.
    for hidden_custom_key in visible_custom_keys:
        if hidden_custom_key in active_custom_keys_set:
            continue

        updated_custom_fields.pop(hidden_custom_key, None)
    # APPGENESIS_MEU_PERFIL_CLEAR_HIDDEN_SUBSEQUENT_VALUES_V1_END

    active_quantity_rule_keys: set[str] = set()
    for quantity_rule in quantity_rules:
        rule_key = str(quantity_rule.get("key") or "").strip().lower()
        if not rule_key:
            continue

        parsed_quantity_items = _resolve_submitted_process_quantity_items(
            submitted_form,
            rule_key,
        )
        active_quantity_rule_keys.add(rule_key)

        storage_key = build_menu_process_quantity_storage_key(MENU_MEU_PERFIL_KEY, rule_key)
        if not storage_key:
            continue

        serialized_quantity_items = serialize_menu_process_quantity_values(parsed_quantity_items)
        if serialized_quantity_items:
            updated_quantity_values[storage_key] = serialized_quantity_items
        elif f"process_quantity_payload__{rule_key}" in submitted_form:
            # Bloco enviado vazio: apaga. Bloco ausente do formulario: mantem os itens.
            updated_quantity_values.pop(storage_key, None)

    if missing_required_custom_labels:
        return _refused("Preencha os campos obrigatórios: " + ", ".join(missing_required_custom_labels) + ".")


    # APPGENESIS_MEU_PERFIL_QUANTITY_PERSISTENCE_V1_START
    # Reforco de persistencia dos Campos Quantidade do Meu perfil.
    #
    # O frontend envia:
    #   process_quantity_payload__<rule_key> = JSON array
    #
    # O valor fica em entity_members.profile_custom_fields (entidade da sessao) com a chave:
    #   quantity__meu_perfil__<rule_key>
    #
    # Este bloco e intencionalmente executado imediatamente antes de regravar
    # existing_profile_fields, para garantir que o ultimo payload submetido
    # prevalece sobre valores antigos.
    for quantity_rule in quantity_rules:
        rule_key = str(quantity_rule.get("key") or "").strip().lower()
        if not rule_key:
            continue

        storage_key = build_menu_process_quantity_storage_key(
            MENU_MEU_PERFIL_KEY,
            rule_key,
        )
        if not storage_key:
            continue

        # Fonte Contactos: so grava disponibilidade e ligacao das proprias linhas (campos nao so leitura).
        if quantity_rule.get("read_only_source"):
            _save_department_source_rule_v1(
                session, write_entity_member, quantity_rule, submitted_form, hidden_meu_perfil_targets,
                process_options,
            )
            continue
        payload_field_name = f"process_quantity_payload__{rule_key}"
        payload_was_submitted = payload_field_name in submitted_form

        parsed_quantity_items = _resolve_submitted_process_quantity_items(
            submitted_form,
            rule_key,
        )

        allowed_repeated_fields = {
            str(field_key or "").strip().lower()
            for field_key in quantity_rule.get("repeated_field_keys", [])
            if str(field_key or "").strip()
        }

        # Bloco Multiplicar oculto por Campos Subsequentes (ex.: Tem filhos = Nao): apaga os itens,
        # como os campos simples ocultos (conjuge).
        if allowed_repeated_fields & hidden_meu_perfil_targets:
            updated_quantity_values.pop(storage_key, None)
            continue

        try:
            max_quantity_items = int(str(quantity_rule.get("max_items") or "1").strip())
        except (TypeError, ValueError):
            max_quantity_items = 1

        max_quantity_items = max(1, min(max_quantity_items, 50))

        cleaned_quantity_items: list[dict[str, str]] = []

        for raw_item in parsed_quantity_items[:max_quantity_items]:
            if not isinstance(raw_item, dict):
                continue

            clean_item: dict[str, str] = {}

            for raw_field_key, raw_field_value in raw_item.items():
                clean_field_key = str(raw_field_key or "").strip().lower()
                clean_field_value = str(raw_field_value or "").strip()

                if not clean_field_key or clean_field_key not in allowed_repeated_fields:
                    continue

                if not clean_field_value:
                    continue

                clean_item[clean_field_key] = clean_field_value

            if clean_item:
                cleaned_quantity_items.append(clean_item)

        duplicate_row = find_duplicate_unique_row_v1(cleaned_quantity_items, quantity_rule.get("unique_fields") or [])
        if duplicate_row:
            return _refused(multiply_unique_duplicate_message_v1(
                        str(quantity_rule.get("label") or rule_key),
                        [option_labels_by_key.get(key) or key for key in quantity_rule.get("unique_fields") or []],
                        duplicate_row,
                    ))
        # Campo de quantidade: o numero manda no numero de linhas (oculto por regra = sem ligacao).
        quantity_key = str(quantity_rule.get("quantity_field_key") or "")
        if quantity_key in custom_field_meta and quantity_key in active_custom_keys_set:
            stored_items = parse_menu_process_quantity_values(existing_quantity_values.get(storage_key))
            field_name = f"custom_field__{quantity_key}"
            old_value = existing_profile_fields.get(quantity_key)
            cleaned_quantity_items, blocked = apply_multiply_quantity_link_v1(
                cleaned_quantity_items,
                stored_items,
                submitted_form.get(field_name) if field_name in submitted_form else old_value,
                old_value,
                max_quantity_items,
            )
            if blocked:
                return _refused(multiply_quantity_blocked_message_v1(
                            option_labels_by_key.get(quantity_key) or quantity_key,
                            str(quantity_rule.get("label") or rule_key),
                            len(stored_items),
                        ))

        serialized_quantity_items = serialize_menu_process_quantity_values(
            cleaned_quantity_items
        )

        if serialized_quantity_items:
            updated_quantity_values[storage_key] = serialized_quantity_items
        elif payload_was_submitted:
            updated_quantity_values.pop(storage_key, None)
    # APPGENESIS_MEU_PERFIL_QUANTITY_PERSISTENCE_V1_END

    # Foto de perfil (campo fixo): nova foto substitui a anterior; "remover" limpa a foto.
    photo_upload = submitted_form.get("profile_photo")
    if hasattr(photo_upload, "filename") and photo_upload.filename:
        new_photo_url, photo_error = save_profile_photo_upload(photo_upload)
        if photo_error:
            return _refused(photo_error)
        delete_profile_photo_file(member.photo_url)
        member.photo_url = new_photo_url
    elif str(submitted_form.get("remove_profile_photo") or "") == "1":
        delete_profile_photo_file(member.photo_url)
        member.photo_url = None

    previous_phone = (member.primary_phone or "").strip()
    previous_login_email = str(user_account.login_email or "").strip().lower()
    member.full_name = clean_full_name
    member.primary_phone = clean_primary_phone
    member.email = clean_login_email
    user_account.login_email = clean_login_email
    member.country = clean_country or None
    member.birth_date = parsed_birth_date
    member.whatsapp_notice_opt_in = parsed_whatsapp_notice_opt_in
    for existing_key in list(existing_profile_fields.keys()):
        if existing_key.startswith("custom_"):
            existing_profile_fields.pop(existing_key, None)
        if existing_key.startswith(f"quantity__{MENU_MEU_PERFIL_KEY}__"):
            existing_profile_fields.pop(existing_key, None)
    existing_profile_fields.update(updated_custom_fields)
    existing_profile_fields.update(updated_quantity_values)
    mirror_meu_perfil_custom_fields_to_member_columns(member, existing_profile_fields)
    if previous_phone != clean_primary_phone:
        member.whatsapp_verification_status = "unknown"
        member.whatsapp_last_check_at = None
        member.whatsapp_last_error = None
        member.whatsapp_last_wa_id = None
        member.whatsapp_last_message_id = None

    # Colunas basicas: dupla escrita (transicao). Campos de Meus dados: so na entidade.
    mirror_member_to_entity(
        session, member, int(write_entity_member.entity_id), previous_login_email, clean_login_email
    )
    write_entity_profile_fields(write_entity_member, existing_profile_fields)
    # Dados que a configuracao atual nao mostra (campo removido/oculto) nao ficam gravados.
    purge_hidden_process_data(
        session, "meu_perfil", apply=True, member=write_entity_member, setting=meu_perfil_setting
    )

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return _refused("Falha ao gravar dados pessoais.")
    return PersonalSaveResult(True, "Dados atualizados com sucesso.", clean_full_name, clean_login_email)
