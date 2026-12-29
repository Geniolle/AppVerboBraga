"""Pendências de um processo (bloco no Home e contador no sino).

A regra vive na configuração do menu (menu_config["pending_rule"]): um registo ativo está
pendente quando o campo que abre tem o valor indicado e o campo que fecha ainda não tem o seu.
Quem recebe sai das permissões (pode alterar o campo que fecha nos registos de outros), nunca
de nomes de funções. docs/specs/pendencias-home-sino-v1.md

Uma vista "os meus registos" (own_records_view) não precisa de regra: está pendente o que o próprio ainda
não respondeu. docs/specs/minhas-escalas-v1.md
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from sqlalchemy import func, select

from appgenesis.models import SidebarMenuSetting
from appgenesis.services import access_filter
from appgenesis.services.own_records_view import dia_e_data, own_records_config
from appgenesis.services.profile import _normalize_process_rule_lookup_text

PENDING_RULE_KEY = "pending_rule"
_REQUIRED = ("field_key", "value", "done_field_key", "done_value")
# Um campo do tipo flag grava "1"/"0"; na configuração escreve-se "Sim"/"Não".
_FLAG_ALIASES = {"1": "sim", "true": "sim", "0": "nao", "false": "nao"}


# ###################################################################################
# (1) REGRA
# ###################################################################################
def normalize_pending_rule_v1(raw: Any) -> dict[str, str]:
    """Regra completa ou {} (regra incompleta não faz nada)."""
    if not isinstance(raw, dict):
        return {}
    rule = {key: str(raw.get(key) or "").strip() for key in (*_REQUIRED, "initial_value", "title")}
    if not all(rule[key] for key in _REQUIRED):
        return {}
    if not rule["initial_value"]:
        del rule["initial_value"]
    rule["field_key"] = rule["field_key"].lower()
    rule["done_field_key"] = rule["done_field_key"].lower()
    return rule


def _norm(value: Any) -> str:
    text = _normalize_process_rule_lookup_text(value)
    return _FLAG_ALIASES.get(text, text)


def is_record_pending_v1(rule: dict[str, str], record: dict[str, Any]) -> bool:
    if str(record.get("state") or "").strip().lower() == "inativo":
        return False
    values = record.get("values") or {}
    return (
        _norm(values.get(rule["field_key"])) == _norm(rule["value"])
        and _norm(values.get(rule["done_field_key"])) != _norm(rule["done_value"])
    )


def apply_initial_value_v1(
    menu_config: Any, values: dict[str, str], stored_values: dict[str, Any]
) -> None:
    """Registo que abre pendência sem o campo que fecha recebe o valor inicial configurado."""
    rule = normalize_pending_rule_v1((menu_config or {}).get(PENDING_RULE_KEY))
    if not rule.get("initial_value") or _norm(values.get(rule["field_key"])) != _norm(rule["value"]):
        return
    done = rule["done_field_key"]
    if not str(values.get(done) or stored_values.get(done) or "").strip():
        values[done] = rule["initial_value"]


# ###################################################################################
# (2) BLOCOS DO HOME
# ###################################################################################
def _is_recipient(
    session: Any, *, entity_id: int, user_id: int, menu_key: str, done_field: str, own: bool = False
) -> bool:
    scope = {"entity_id": entity_id, "user_id": user_id, "menu_key": menu_key}
    if not access_filter.can_act_on_menu_v1(session, action="editar", **scope):
        return False
    # "departamento": o historico ja so traz os registos dos departamentos do utilizador.
    # own: a lista já só traz o que é de quem está a ver, seja qual for a Condição.
    if not own and access_filter.record_scope_for_menu_v1(session, **scope) not in {
        "todos", access_filter.DEPARTMENT_RECORD_SCOPE_V1
    }:
        return False
    levels = access_filter.object_field_levels_v1(session, **scope)
    return levels is None or levels.get(done_field, False)


def _weekday_cell(value: Any) -> str:
    try:
        return dia_e_data(date.fromisoformat(str(value or "").strip()[:10]))
    except ValueError:
        return _display(value, "date", short=True)


def _display(value: Any, field_type: str, *, short: bool = False) -> str:
    text = str(value or "").strip()
    if field_type == "flag":
        return "Sim" if _norm(text) == "sim" else "Não"
    if field_type == "date" and len(text) == 10 and text[4] == "-" and text[7] == "-":
        return f"{text[8:]}/{text[5:7]}" if short else f"{text[8:]}/{text[5:7]}/{text[:4]}"
    return text or "-"


def _list_fields(item: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """(campos por chave, chaves de Exibir na lista que são campos)."""
    fields = {str(f.get("key") or "").lower(): f for f in item.get("process_field_options") or []}
    keys = [
        str(column.get("field_key") or "").lower()
        for column in item.get("process_list_columns") or []
        if column.get("source_kind") == "field" and column.get("field_key")
    ]
    return fields, [key for key in dict.fromkeys(keys) if key in fields]


def record_summary_v1(
    item: dict[str, Any], record: dict[str, Any], *, skip: Any = (), limit: int | None = 3, weekday_key: str = "",
) -> str:
    """O que distingue o registo, numa linha: as primeiras colunas da lista que estão preenchidas.

    weekday_key: campo de data que aparece com o dia da semana antes (Qua 17/02).
    """
    fields, keys = _list_fields(item)
    values = record.get("values") or {}
    cells = [
        _weekday_cell(values.get(key)) if weekday_key and key == weekday_key else
        _display(values.get(key), str(fields[key].get("field_type") or ""), short=True) for key in keys if key not in skip
    ]
    return " · ".join([cell for cell in cells if cell != "-"][:limit])


def _answer_options(menu_config: Any, own: dict[str, Any]) -> list[dict[str, Any]]:
    """Botões do Home: as opções da lista do campo da resposta. Só as que não confirmam pedem confirmação."""
    field = next(
        (f for f in (menu_config or {}).get("additional_fields") or []
         if isinstance(f, dict) and str(f.get("key") or "").strip().lower() == own["answer"]), {},
    )
    # Sem "confirmed" na configuração, nenhuma opção é especial.
    confirmed = _norm(own.get("confirmed"))
    options = [" ".join(str(option or "").split()) for option in field.get("manual_list_items") or []]
    return [
        {
            "value": option, "confirms": not confirmed or _norm(option) == confirmed,
            # No botão, a ação e não o estado.
            "label": "Confirmar" if confirmed and _norm(option) == confirmed else option,
        }
        for option in options if option
    ]


def build_pending_blocks_v1(
    session: Any,
    *,
    entity_id: int | None,
    user_id: int | None,
    sidebar_menu_settings: list[dict[str, Any]],
    visible_menu_keys: Any,
    history_map: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Um bloco por processo com pendências que este utilizador pode resolver.

    history_map já vem filtrado pela Condição do perfil.
    """
    if entity_id is None or user_id is None:
        return []
    visible = set(visible_menu_keys or [])
    blocks: list[dict[str, Any]] = []
    for item in sidebar_menu_settings:
        menu_key = str(item.get("key") or "").strip().lower()
        label = str(item.get("label") or menu_key)
        own = own_records_config(item.get("menu_config"))
        rule = normalize_pending_rule_v1((item.get("menu_config") or {}).get(PENDING_RULE_KEY))
        if not (own or rule) or menu_key not in visible:
            continue
        done_field = own["answer"] if own else rule["done_field_key"]
        records = [
            row for row in history_map.get(menu_key) or []
            if (not str((row.get("values") or {}).get(done_field) or "").strip() if own
                else is_record_pending_v1(rule, row))
        ]
        if not records or not _is_recipient(
            session, entity_id=entity_id, user_id=user_id, menu_key=menu_key, done_field=done_field, own=bool(own)
        ):
            continue
        fields, keys = _list_fields(item)
        # O campo que fecha fica sempre no fim: o sino não o mostra.
        keys = [key for key in keys if key != done_field]
        keys += [done_field] if done_field in fields else []
        blocks.append(
            {
                "menu_key": menu_key,
                "label": label,
                "own": bool(own),
                "answers": _answer_options(item.get("menu_config"), own) if own else [],
                "icon_key": (item.get("menu_config") or {}).get("sidebar_icon") or "",
                "title": f"{label} por confirmar" if own else rule["title"] or label,
                "columns": [fields[key].get("label") or key for key in keys],
                "rows": [
                    {
                        "record_id": row.get("record_id"),
                        "section_key": row.get("section_key") or "",
                        # Do próprio: tudo o que está preenchido, para duas escalas do mesmo dia não parecerem iguais.
                        "about": record_summary_v1(item, row, skip={done_field}, limit=None) if own else "",
                        "cells": [
                            _display(
                                (row.get("values") or {}).get(key), str(fields[key].get("field_type") or ""),
                                short=bool(own),
                            )
                            for key in keys
                        ],
                    }
                    for row in records
                ],
            }
        )
    return blocks


def own_confirmed_blocks_v1(
    *, sidebar_menu_settings: list[dict[str, Any]], visible_menu_keys: Any,
    history_map: dict[str, list[dict[str, Any]]], skip: Any = (),
) -> list[dict[str, Any]]:
    """O que o próprio já confirmou, de hoje em diante (a lista da vista só traz isso). Informa: não é pendência."""
    visible, blocks = set(visible_menu_keys or []), []
    for item in sidebar_menu_settings:
        menu_key = str(item.get("key") or "").strip().lower()
        own = own_records_config(item.get("menu_config"))
        if not own or not own.get("confirmed") or menu_key not in visible:
            continue
        rows = [
            {
                "record_id": row.get("record_id"), "section_key": row.get("section_key") or "",
                "about": record_summary_v1(item, row, skip={own["answer"]}, limit=None), "cells": [],
                "swap_requested": row.get("swap") == "requested",
            }
            for row in history_map.get(menu_key) or []
            if row.get("record_id") not in skip
            and _norm((row.get("values") or {}).get(own["answer"])) == _norm(own["confirmed"])
            # Confirmada e sem nada em aberto (ex.: troca concluida): sai da lista.
            and row.get("swap") == "requested"
        ]
        if rows:
            label = str(item.get("label") or menu_key)
            blocks.append({
                "menu_key": menu_key, "label": label, "title": label, "own": False, "confirmed": True, "columns": [],
                "icon_key": (item.get("menu_config") or {}).get("sidebar_icon") or "", "rows": rows,
            })
    return blocks


def _source_icon(sidebar_menu_settings: list[dict[str, Any]], own: dict[str, Any]) -> tuple[str, str]:
    """(icon_key, icon_menu_key) do processo de origem, como no cartão do líder. Vazio se não existir."""
    source = str(own.get("menu") or "").strip().lower()
    item = next((i for i in sidebar_menu_settings if str(i.get("key") or "").strip().lower() == source), None)
    return ((item or {}).get("menu_config") or {}).get("sidebar_icon") or "", source if item else ""


def own_refused_blocks_v1(
    *, sidebar_menu_settings: list[dict[str, Any]], visible_menu_keys: Any,
    history_map: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Escalas que o próprio recusou e o líder ainda não decidiu: "Aguarda o líder" no Home (não no sino).

    Recusada = tem resposta e não é a que confirma. O líder fecha-a ao trocar a pessoa (keep_answer limpa a resposta).
    """
    visible, blocks = set(visible_menu_keys or []), []
    for item in sidebar_menu_settings:
        menu_key = str(item.get("key") or "").strip().lower()
        own = own_records_config(item.get("menu_config"))
        if not own or not own.get("confirmed") or menu_key not in visible:
            continue
        confirmed = _norm(own["confirmed"])
        rows = []
        for row in history_map.get(menu_key) or []:
            answer = _norm((row.get("values") or {}).get(own["answer"]))
            if answer and answer != confirmed:
                about = record_summary_v1(item, row, skip={own["answer"]}, limit=None)
                rows.append({"record_id": row.get("record_id"), "section_key": row.get("section_key") or "",
                             "about": about, "cells": [about, "-"]})
        if rows:
            label = str(item.get("label") or menu_key)
            title = str(own.get("title") or "").strip() or label
            icon_key, icon_menu_key = _source_icon(sidebar_menu_settings, own)
            blocks.append({
                "menu_key": menu_key, "label": title, "title": title, "own": False, "refused_waiting": True,
                "columns": [], "icon_key": icon_key, "icon_menu_key": icon_menu_key, "rows": rows,
            })
    return blocks


def own_swap_waiting_blocks_v1(
    *, sidebar_menu_settings: list[dict[str, Any]], visible_menu_keys: Any,
    history_map: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Pedidos de troca que eu fiz e ainda nenhum colega aceitou: "Aguarda o colega" no Home (não no sino)."""
    visible, blocks = set(visible_menu_keys or []), []
    for item in sidebar_menu_settings:
        menu_key = str(item.get("key") or "").strip().lower()
        own = own_records_config(item.get("menu_config"))
        if not own or not own.get("confirmed") or menu_key not in visible:
            continue
        rows = []
        for row in history_map.get(menu_key) or []:
            if row.get("swap") == "requested":
                about = record_summary_v1(item, row, skip={own["answer"]}, limit=None, weekday_key=own["date"])
                rows.append({"record_id": row.get("record_id"), "section_key": row.get("section_key") or "",
                             "about": about, "cells": [about, "-"]})
        if rows:
            icon_key, icon_menu_key = _source_icon(sidebar_menu_settings, own)
            blocks.append({
                "menu_key": menu_key, "label": "Solicitação de troca", "title": "Solicitação de troca", "own": False,
                "swap_waiting": True, "columns": [], "rows": rows, "icon_key": icon_key, "icon_menu_key": icon_menu_key,
            })
    return blocks


# ###################################################################################
# (3) GRAVAR A REGRA (Definições)
# ###################################################################################
def update_sidebar_menu_pending_rule_v1(session: Any, menu_key: str, raw_rule: dict[str, Any]) -> tuple[bool, str]:
    """Grava ou remove (tudo vazio) a regra de pendência do menu."""
    clean_menu_key = str(menu_key or "").strip().lower()
    row = session.execute(
        select(SidebarMenuSetting).where(func.lower(func.trim(SidebarMenuSetting.menu_key)) == clean_menu_key)
    ).scalar_one_or_none()
    if row is None:
        return False, "Menu não encontrado."
    try:
        menu_config = json.loads(row.menu_config or "{}")
    except json.JSONDecodeError:
        return False, "A configuração do menu está inválida."

    if not any(str(raw_rule.get(key) or "").strip() for key in (*_REQUIRED, "initial_value", "title")):
        menu_config.pop(PENDING_RULE_KEY, None)
    else:
        rule = normalize_pending_rule_v1(raw_rule)
        if not rule:
            return False, "Preencha os dois campos e os dois valores."
        field_keys = {
            str(field.get("key") or "").strip().lower()
            for field in menu_config.get("additional_fields") or []
            if isinstance(field, dict)
        }
        if rule["field_key"] not in field_keys or rule["done_field_key"] not in field_keys:
            return False, "Escolha campos deste processo."
        menu_config[PENDING_RULE_KEY] = rule

    row.menu_config = json.dumps(menu_config, ensure_ascii=False)
    session.commit()
    return True, ""
