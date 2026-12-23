"""Menus Lugares da escala e Incompatibilidades da escala (docs/specs/escala-automatica-v1.md, 4.2 e 4.3).

  python -m scripts.menu_lugares_escala_v1 --menu-escala escala_de_trabalho --menu-equipa equipa --entidade 1 [--gravar]

Sem --gravar, mostra o que faria e não grava. --entidade é o id interno. O departamento, a função e a sala são
cópias dos campos da Escala; os dias e as semanas são os da Equipa. Os rótulos e as listas são só o valor
inicial: editam-se depois em Definições > Menu. Não toca em funções nem perfis: o acesso dá-se em
Administrativo > Perfil de autorização.
"""

from __future__ import annotations

import argparse
import copy
import json

from sqlalchemy import text

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import create_sidebar_menu_setting
from appgenesis.services.department_memberships import DEPARTMENT_ROLES_LIST_SOURCE
from appgenesis.services.department_record_scope import is_department_field_v1
from appgenesis.services.process_settings.subsequent_field_service import normalize_menu_process_subsequent_fields

SLOTS_LABEL, CONFLICTS_LABEL = "Lugares da escala", "Incompatibilidades da escala"
EVERY_WEEK = "Todas"
QUANTITIES = [str(number) for number in range(1, 11)]
SAME_DEPARTMENT, OTHER_DEPARTMENTS = "Uma função deste departamento", "Qualquer função de outro departamento"


def _find(fields: list[dict], matches, message: str) -> dict:
    found = [field for field in fields if matches(field)]
    if len(found) != 1:
        raise SystemExit(f"PARADO: {message}")
    return found[0]


def _source_fields(scale: dict) -> tuple[dict, dict, list[dict]]:
    """(departamento, função, outros campos de lista da vaga única, ex.: Sala) da Escala."""
    fields = scale.get("additional_fields") or []
    department = _find(fields, is_department_field_v1, "a Escala não tem um só campo de departamento.")
    role = _find(
        fields, lambda field: field.get("list_source_type") == DEPARTMENT_ROLES_LIST_SOURCE,
        "a Escala não tem um só campo com a fonte Cargos do departamento.",
    )
    slot_keys = set(scale.get("single_slot_fields") or []) - {department["key"], role["key"]}
    return department, role, [f for f in fields if f["key"] in slot_keys and f.get("field_type") == "list"]


def _scale_options(team: dict, option: str) -> list[str]:
    """Valores da lista que a Equipa usa nesta opção da escala."""
    rule = next((r for r in team.get("process_quantity_fields") or [] if r.get("scale_fields")), None)
    if rule is None:
        raise SystemExit("PARADO: a Equipa não tem a configuração da escala.")
    key = rule["scale_fields"].get(option)
    field = next((f for f in team["additional_fields"] if f["key"] == key), {})
    if not field.get("manual_list_items"):
        raise SystemExit(f"PARADO: a Equipa não tem a lista da opção {option}.")
    return list(field["manual_list_items"])


def _manual_list(key: str, label: str, items: list[str]) -> tuple[dict, dict]:
    """(campo, lista do menu) de uma lista manual."""
    list_key, items_csv = f"list_{key.removeprefix('custom_')}", ", ".join(items)
    field = {
        "key": key, "label": label, "field_type": "list", "list_source_type": "manual", "list_key": list_key,
        "manual_list_key": list_key, "manual_list_items": items, "manual_list_items_csv": items_csv,
    }
    return field, {"key": list_key, "label": label, "field_type": "manual", "items": items, "items_csv": items_csv}


def _menu_config(base: dict, scale: dict, *, singular: str, plural: str, icon: str,
                 fields: list[dict], lists: list[dict], rules: list[dict], unique: list[str]) -> dict:
    header = "custom_registo"
    keys = [field["key"] for field in fields]
    headers = {key: header for key in keys}
    used_lists = {field.get("list_key") for field in fields if field.get("list_key")}
    copied_lists = [item for item in scale.get("process_lists") or [] if item.get("key") in used_lists]
    copied_rules = [
        rule for rule in scale.get("subsequent_fields") or []
        if rule.get("field_key") in headers and rule.get("trigger_field") in headers
    ]
    return {
        **base,
        "sidebar_icon": icon,
        "sidebar_section": scale.get("sidebar_section") or base.get("sidebar_section"),
        "visibility_scopes": copy.deepcopy(scale.get("visibility_scopes") or base.get("visibility_scopes")),
        "additional_fields": [
            # O nome da aba e o titulo dos cartoes: "[aba] ativos".
            {"key": header, "label": plural, "field_type": "header", "is_required": False},
            *({**copy.deepcopy(field), "header_key": header, "is_required": True} for field in fields),
        ],
        "process_lists": copy.deepcopy([*copied_lists, *lists]),
        "visible_fields": [header, *keys],
        "visible_field_headers": headers,
        "process_visible_fields": [header, *keys],
        "process_visible_fields_configured": True,
        "process_visible_headers": [header],
        "process_visible_field_rows": [
            {"field_key": key, "header_key": header, "display_order": order} for order, key in enumerate(keys, start=1)
        ],
        "process_visible_field_header_map": dict(headers),
        "subsequent_fields": normalize_menu_process_subsequent_fields([*copied_rules, *rules]),
        "unique_fields": unique,
        "process_list_config": {**base["process_list_config"], "singular_label": singular, "plural_label": plural},
    }


def slots_config(scale: dict, team: dict, base: dict) -> dict:
    """Quantas pessoas são precisas por função, dia da semana e semana do mês."""
    department, role, slot_fields = _source_fields(scale)
    weekday, weekdays = _manual_list("custom_dia_da_semana", "Dia da semana", _scale_options(team, "weekday"))
    week, weeks = _manual_list(
        "custom_semana_do_mes", "Semana do mês", [EVERY_WEEK, *_scale_options(team, "preferred_week")]
    )
    quantity, quantities = _manual_list("custom_quantidade", "Quantidade de pessoas", QUANTITIES)
    fields = [department, role, *slot_fields, weekday, week, quantity]
    return _menu_config(
        base, scale, singular="Lugar", plural="Lugares", icon="event", fields=fields,
        lists=[weekdays, weeks, quantities], rules=[], unique=[field["key"] for field in fields[:-1]],
    )


def conflicts_config(scale: dict, base: dict) -> dict:
    """Funções que a mesma pessoa não pode acumular na mesma data. Sem registos, nada fica bloqueado."""
    department, role, _ = _source_fields(scale)
    reach, reaches = _manual_list("custom_incompativel_com", "Incompatível com", [SAME_DEPARTMENT, OTHER_DEPARTMENTS])
    other = {**role, "key": "custom_funcao_incompativel", "label": "Função incompatível"}
    fields = [department, role, reach, other]
    return _menu_config(
        base, scale, singular="Conflito de funções", plural="Conflitos de funções", icon="users",
        fields=fields, lists=[reaches],
        rules=[{
            "trigger_field": reach["key"], "field_key": other["key"], "operator": "equals",
            "trigger_value": SAME_DEPARTMENT, "target_type": "field", "effect": "show",
        }],
        unique=[field["key"] for field in fields],
    )


def _read(session, menu_key: str, entity_id: int) -> dict:
    raw = session.execute(
        text("SELECT menu_config FROM sidebar_menu_settings "
             "WHERE menu_key = :menu AND entity_id = :entity AND NOT COALESCE(is_deleted, false)"),
        {"menu": menu_key, "entity": entity_id},
    ).scalar()
    if raw is None:
        raise SystemExit(f"PARADO: a entidade não tem o menu {menu_key}.")
    return json.loads(raw)


def create_menus(session, *, scale_key: str, team_key: str, entity_id: int) -> dict[str, dict]:
    """Cria os dois menus (sem commit) e devolve {chave: configuração}."""
    scale, team = _read(session, scale_key, entity_id), _read(session, team_key, entity_id)
    created = {}
    for label, build in (
        (SLOTS_LABEL, lambda base: slots_config(scale, team, base)),
        (CONFLICTS_LABEL, lambda base: conflicts_config(scale, base)),
    ):
        ok, error, key = create_sidebar_menu_setting(session, entity_id, label, commit=False)
        if not ok:
            raise SystemExit(f"PARADO: {label}: {error}")
        config = build(_read(session, key, entity_id))
        done = session.execute(
            text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE menu_key = :menu AND entity_id = :entity"),
            {"config": json.dumps(config, ensure_ascii=False), "menu": key, "entity": entity_id},
        ).rowcount
        if done != 1:
            raise SystemExit(f"PARADO: a gravação atingiu {done} linhas.")
        created[key] = config
    return created


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--menu-escala", required=True)
    parser.add_argument("--menu-equipa", required=True)
    parser.add_argument("--entidade", type=int, required=True)
    parser.add_argument("--gravar", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as session:
        created = create_menus(
            session, scale_key=args.menu_escala, team_key=args.menu_equipa, entity_id=args.entidade
        )
        for key, config in created.items():
            print(f"{key}:", ", ".join(field["label"] for field in config["additional_fields"][1:]))
        if args.gravar:
            session.commit()
            print("GRAVADO")
        else:
            session.rollback()
            print("SEM GRAVAR")


if __name__ == "__main__":
    main()
