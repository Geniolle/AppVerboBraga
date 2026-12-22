"""Limpeza de dados ocultos: o que a configuracao atual de um processo nao mostra nao fica gravado.

Regra (pedido do utilizador, 2026-12-10): quando um campo deixa de ser visivel (removido da
configuracao, deixa de ser Multiplicar, ou fica oculto por Campos Subsequentes) o seu conteudo
e eliminado. Se voltar a aparecer, o utilizador preenche de novo.

E sem estado: compara os dados gravados com a configuracao ATUAL do processo.
- Meus dados (entity_members): chaves custom_* e quantity__meu_perfil__*.
- Outros processos por utilizador (entity_members): process__<menu>__*, quantity__<menu>__*.
- Registos de processo (process_records.values_json): chaves custom_*.
So toca em chaves de campos configuraveis (custom_*); campos fixos nao mudam.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models.process_record import ProcessRecord
from appgenesis.models.entity_scoped import EntityMember
from appgenesis.services.process_settings.normalizers import resolve_menu_key_alias
from appgenesis.services.profile import (
    filter_process_fields_by_hidden_targets,
    get_hidden_process_targets_from_rules,
    is_readonly_subsequent_rule,
    parse_menu_process_quantity_values,
    serialize_menu_process_quantity_values,
)

MEU_PERFIL_MENU_KEY = "meu_perfil"
# Menus de sistema com dados proprios (nao sao campos de processo do utilizador).
SKIPPED_MENU_KEYS = frozenset({"perfil_de_autorizacao"})
# Campos fixos de Meus dados que podem acionar regras (valores vem das colunas da ficha).
MEU_PERFIL_BUILTIN_TRIGGERS = frozenset({"nome", "telefone", "email", "pais", "data_nascimento"})


@dataclass
class PurgePlan:
    """O que sai: chaves por ficha (entity_members) e por registo (process_records)."""

    member_keys: dict[tuple[int, int], list[str]] = field(default_factory=dict)
    record_keys: dict[int, list[str]] = field(default_factory=dict)

    @property
    def affected_people(self) -> int:
        return len(self.member_keys)

    @property
    def affected_records(self) -> int:
        return len(self.record_keys)

    def is_empty(self) -> bool:
        return not self.member_keys and not self.record_keys


def _key(value: Any) -> str:
    return str(value or "").strip().lower()


def _menu_setting(session: Session, menu_key: str) -> dict[str, Any] | None:
    clean_menu = resolve_menu_key_alias(menu_key)
    for row in get_sidebar_menu_settings(session):
        if resolve_menu_key_alias(row.get("key")) == clean_menu:
            return row
    return None


def _rules(setting: dict[str, Any]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for storage_key in ("process_subsequent_fields", "subsequent_fields", "process_subsequent_rules"):
        raw_rules = setting.get(storage_key)
        if isinstance(raw_rules, list):
            # Regras "so leitura" nunca ocultam: o campo continua visivel e os dados ficam.
            rules.extend(rule for rule in raw_rules if isinstance(rule, dict) and not is_readonly_subsequent_rule(rule))
    return rules


@dataclass
class _MenuShape:
    visible_fields: list[str]
    section_map: dict[str, str]
    quantity_rules: dict[str, list[str]]
    rules: list[dict[str, Any]]


def _menu_shape(setting: dict[str, Any]) -> _MenuShape | None:
    field_types = {
        _key(item.get("key")): _key(item.get("field_type"))
        for item in setting.get("process_additional_fields") or []
        if isinstance(item, dict) and _key(item.get("key"))
    }
    quantity_rules: dict[str, list[str]] = {}
    for rule in setting.get("process_quantity_fields") or []:
        if not isinstance(rule, dict) or not _key(rule.get("key")):
            continue
        repeated = [_key(k) for k in rule.get("repeated_field_keys") or [] if _key(k)]
        if repeated:
            quantity_rules[_key(rule.get("key"))] = repeated
    repeated_keys = {k for keys in quantity_rules.values() for k in keys}
    visible = [
        _key(raw)
        for raw in setting.get("process_visible_fields") or []
        if _key(raw) and field_types.get(_key(raw)) != "header"
    ]
    if not visible:
        # Processo sem campos visiveis configurados: nao se sabe o que e lixo, nao se apaga nada.
        return None
    section_map = {
        _key(row.get("field_key")): _key(row.get("header_key"))
        for row in setting.get("process_visible_field_rows") or []
        if isinstance(row, dict) and _key(row.get("field_key"))
    }
    return _MenuShape(
        visible_fields=[k for k in visible if k not in repeated_keys],
        section_map=section_map,
        quantity_rules={
            rule_key: keys for rule_key, keys in quantity_rules.items() if all(k in visible for k in keys)
        },
        rules=_rules(setting),
    )


def _active(shape: _MenuShape, values: dict[str, Any]) -> tuple[set[str], dict[str, list[str]]]:
    """Campos simples e regras Multiplicar que esta pessoa/registo ve com os seus valores."""
    hidden = get_hidden_process_targets_from_rules(shape.rules, values)
    active_fields = set(filter_process_fields_by_hidden_targets(shape.visible_fields, hidden, shape.section_map))
    active_rules = {
        rule_key: keys
        for rule_key, keys in shape.quantity_rules.items()
        if len(filter_process_fields_by_hidden_targets(keys, hidden, shape.section_map)) == len(keys)
    }
    return active_fields, active_rules


def _clean_quantity(raw_value: Any, allowed_keys: list[str]) -> tuple[bool, Any]:
    """Itens Multiplicar so com os campos do grupo. Devolve (mudou, novo valor ou None se vazio)."""
    items = parse_menu_process_quantity_values(raw_value if isinstance(raw_value, str) else json.dumps(raw_value))
    cleaned = [item for item in ({k: v for k, v in item.items() if k in allowed_keys} for item in items) if item]
    if not cleaned:
        return True, None
    return cleaned != items, serialize_menu_process_quantity_values(cleaned)


def _member_values(member: EntityMember, fields: dict[str, Any], menu_key: str) -> dict[str, Any]:
    if menu_key == MEU_PERFIL_MENU_KEY:
        values = {k: v for k, v in fields.items() if k.startswith("custom_")}
        values.update(
            {
                "nome": member.full_name or "",
                "telefone": member.primary_phone or "",
                "email": member.email or "",
                "pais": member.country or "",
                "data_nascimento": member.birth_date.isoformat() if member.birth_date else "",
            }
        )
        return values
    prefix = f"process__{menu_key}__"
    return {k[len(prefix):]: v for k, v in fields.items() if k.startswith(prefix)}


def _stale_member_keys(member: EntityMember, shape: _MenuShape, menu_key: str) -> tuple[list[str], dict[str, Any]]:
    """Chaves a apagar e chaves Multiplicar a reescrever (itens com campos fora do grupo)."""
    fields = dict(member.profile_custom_fields or {})
    active_fields, active_rules = _active(shape, _member_values(member, fields, menu_key))
    is_meu_perfil = menu_key == MEU_PERFIL_MENU_KEY
    field_prefix = "custom_" if is_meu_perfil else f"process__{menu_key}__"
    quantity_prefix = f"quantity__{menu_key}__"

    stale: list[str] = []
    rewrites: dict[str, Any] = {}
    for storage_key, raw_value in fields.items():
        if storage_key.startswith(quantity_prefix):
            rule_key = storage_key[len(quantity_prefix):]
            if rule_key not in active_rules:
                stale.append(storage_key)
                continue
            changed, cleaned = _clean_quantity(raw_value, active_rules[rule_key])
            if cleaned is None:
                stale.append(storage_key)
            elif changed:
                rewrites[storage_key] = cleaned
        elif storage_key.startswith(field_prefix):
            field_key = storage_key if is_meu_perfil else storage_key[len(field_prefix):]
            if field_key.startswith("custom_") and field_key not in active_fields:
                stale.append(storage_key)
    return stale, rewrites


def _stale_record_keys(values: dict[str, Any], shape: _MenuShape) -> list[str]:
    active_fields, _ = _active(shape, values)
    return [k for k in values if k.startswith("custom_") and k not in active_fields]


def purge_hidden_process_data(
    session: Session,
    menu_key: str,
    *,
    apply: bool,
    member: EntityMember | None = None,
    setting: dict[str, Any] | None = None,
) -> PurgePlan:
    """Calcula (e com apply=True apaga) os dados que a configuracao atual do processo nao mostra.
    Nao faz commit: quem chama decide (permite simular dentro de uma transacao a desfazer).
    Com member: so essa ficha (gravacao do proprio utilizador); os registos do processo ficam.
    setting: configuracao ja resolvida por quem chama (senao le-se a atual)."""
    plan = PurgePlan()
    clean_menu = resolve_menu_key_alias(menu_key)
    if not clean_menu or clean_menu in SKIPPED_MENU_KEYS:
        return plan
    if setting is None:
        setting = _menu_setting(session, clean_menu)
    shape = _menu_shape(setting) if setting else None
    if shape is None:
        return plan
    # Regra acionada por campo cujo valor nao se conhece aqui: nao se avalia, nao se apaga nada.
    known_builtins = MEU_PERFIL_BUILTIN_TRIGGERS if clean_menu == MEU_PERFIL_MENU_KEY else frozenset()
    for rule in shape.rules:
        trigger = _key(rule.get("trigger_field") or rule.get("trigger_field_key"))
        if trigger and not trigger.startswith("custom_") and trigger not in known_builtins:
            return plan

    members = [member] if member is not None else session.scalars(select(EntityMember)).all()
    for row in members:
        stale, rewrites = _stale_member_keys(row, shape, clean_menu)
        if not stale and not rewrites:
            continue
        plan.member_keys[(int(row.entity_id), int(row.id))] = stale + list(rewrites)
        if apply:
            fields = dict(row.profile_custom_fields or {})
            for storage_key in stale:
                fields.pop(storage_key, None)
            fields.update(rewrites)
            row.profile_custom_fields = fields

    if member is None and clean_menu != MEU_PERFIL_MENU_KEY:
        for record in session.scalars(select(ProcessRecord).where(ProcessRecord.menu_key == clean_menu)).all():
            try:
                values = json.loads(record.values_json or "{}")
            except json.JSONDecodeError:
                continue
            if not isinstance(values, dict):
                continue
            stale = _stale_record_keys(values, shape)
            if not stale:
                continue
            plan.record_keys[int(record.id)] = stale
            if apply:
                for storage_key in stale:
                    values.pop(storage_key, None)
                record.values_json = json.dumps(values, ensure_ascii=False)

    if apply:
        session.flush()
    return plan


__all__ = ["PurgePlan", "purge_hidden_process_data"]
