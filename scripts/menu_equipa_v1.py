"""Configuração do menu Equipa (docs/specs/equipa-v1.md). Sem --gravar, mostra o que faria e não grava.

  python -m scripts.menu_equipa_v1 criar --entidade 1 [--gravar]
  python -m scripts.menu_equipa_v1 retirar-do-colaborador --entidade 1 [--gravar]
  python -m scripts.menu_equipa_v1 escala --entidade 1 --dias "Domingo,Quarta-feira" [--gravar]

--entidade é o id interno. Os campos são cópias dos de Colaborador (menu membresia). Não toca em funções
nem perfis: o acesso ao menu dá-se em Administrativo > Perfil de autorização.
"""

from __future__ import annotations

import argparse
import copy
import json
import uuid

from sqlalchemy import text

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import create_sidebar_menu_setting
from appgenesis.services.contactos_view import DEPARTMENT_RULE_KEY
from appgenesis.services.department_memberships import split_department_rule_keys

SOURCE, TARGET = "membresia", "equipa"
HEADER = "custom_equipa"
PERSON_FIELDS = ("custom_nome", "custom_telefone", "custom_email")
VERSIONS = (
    "process_additional_fields_refresh_version",
    "process_visible_fields_refresh_version",
    "sidebar_global_refresh_version",
)


def _versions() -> dict[str, str]:
    return {name: str(uuid.uuid4()) for name in VERSIONS}


def _department_rule(source: dict) -> tuple[dict, str, str, str]:
    """(grupo Multiplicar, campo do departamento, do cargo e da função) de Colaborador."""
    rule = next((r for r in source.get("process_quantity_fields") or [] if r.get("key") == DEPARTMENT_RULE_KEY), None)
    if rule is None:
        raise SystemExit("PARADO: Colaborador não tem o grupo de departamentos.")
    keys, positions = split_department_rule_keys(rule["repeated_field_keys"], source["additional_fields"])
    if not positions:
        raise SystemExit("PARADO: Colaborador não tem o campo com a fonte Cargos do departamento.")
    return rule, keys[0], keys[1], positions


def team_config(source: dict, base: dict) -> dict:
    """Configuração da Equipa: dados da pessoa e uma linha fixa por departamento, com a função editável."""
    rule, department, role, positions = _department_rule(source)
    by_key = {field["key"]: field for field in source["additional_fields"]}
    keys = [key for key in PERSON_FIELDS if key in by_key] + [department, role, positions]
    fields = [{"key": HEADER, "label": "Liderados", "field_type": "header", "is_required": False}]
    for key in keys:
        field = copy.deepcopy(by_key[key])
        field.pop("field_group", None)
        fields.append({**field, "header_key": HEADER, "is_required": False})
    headers = {key: HEADER for key in keys}
    return {
        **base,
        "process_layout": "list",
        "sidebar_icon": "groups",
        "sidebar_section": source.get("sidebar_section") or base.get("sidebar_section"),
        "additional_fields": fields,
        "visible_fields": [HEADER, *keys],
        "visible_field_headers": headers,
        "process_visible_fields": [HEADER, *keys],
        "process_visible_fields_configured": True,
        "process_visible_headers": [HEADER],
        "process_visible_field_rows": [
            {"field_key": key, "header_key": HEADER, "display_order": order} for order, key in enumerate(keys, start=2)
        ],
        "process_visible_field_header_map": dict(headers),
        "process_quantity_fields": [{
            **copy.deepcopy(rule),
            "header_key": HEADER,
            "repeated_field_keys": [department, role, positions],
            "read_only_fields": [department, role],
            "max_items": max(int(rule.get("max_items") or 0), 10),
        }],
        "process_list_config": {
            "layout": "list",
            "columns": [
                {"field_key": key, "source_kind": "field"}
                for key in ("custom_nome", "custom_telefone", department)
                if key in headers
            ],
            "sort_field": "custom_nome",
            "singular_label": "Pessoa",
            "plural_label": "Liderados",
            "state_enabled": False,
            "show_system_column": False,
        },
        **_versions(),
    }


def without_positions(source: dict) -> dict:
    """Colaborador sem a função no departamento. As funções gravadas ficam na tabela dos vínculos."""
    _, _, _, positions = _department_rule(source)
    out = copy.deepcopy(source)
    out["additional_fields"] = [field for field in out["additional_fields"] if field["key"] != positions]
    for name in ("visible_fields", "process_visible_fields"):
        out[name] = [key for key in out.get(name) or [] if key != positions]
    for name in ("visible_field_headers", "process_visible_field_header_map"):
        out[name] = {key: value for key, value in (out.get(name) or {}).items() if key != positions}
    out["process_visible_field_rows"] = [
        row for row in out.get("process_visible_field_rows") or [] if row["field_key"] != positions
    ]
    for rule in out["process_quantity_fields"]:
        for name in ("repeated_field_keys", "read_only_fields", "unique_fields"):
            if name in rule:
                rule[name] = [key for key in rule[name] if key != positions]
    if f'"{positions}"' in json.dumps(out):
        raise SystemExit(f"PARADO: {positions} ainda é usado noutra parte da configuração de Colaborador.")
    return {**out, **_versions()}


# Opções da escala: (opção interna, campo, rótulo, tipo, recolhido em Mais opções). Os rótulos e as listas são
# só o valor inicial: editam-se depois em Definições > Menu.
SCALE_GROUP = "custom_mais_opcoes_da_escala"
SCALE_FIELDS = (
    ("priority", "custom_hierarquia", "Hierarquia", "number", False),
    ("extra", "custom_pode_ajudar_mais", "Pode ajudar mais (vezes por mês)", "number", False),
    ("weekday", "custom_dias_de_culto", "Dias de culto", "list", True),
    ("preferred_week", "custom_semana_preferencial", "Semana preferencial", "list", True),
    ("every_month", "custom_alocar_todos_os_meses", "Alocar todos os meses", "flag", True),
    ("communion", "custom_ceia_alternada", "Ceia alternada", "flag", True),
)
SCALE_WEEKS = ["1.ª semana", "2.ª semana", "3.ª semana", "4.ª semana", "Última semana"]


def with_scale(team: dict, source: dict, weekdays: list[str]) -> dict:
    """Equipa com a disponibilidade (só ver) e a configuração da escala em cada linha."""
    out = copy.deepcopy(team)
    fields = out["additional_fields"]
    rule = next((r for r in out["process_quantity_fields"] if r.get("key") == DEPARTMENT_RULE_KEY), None)
    if rule is None:
        raise SystemExit("PARADO: a Equipa não tem o grupo de departamentos.")
    if rule.get("scale_fields"):
        raise SystemExit("PARADO: a Equipa já tem a configuração da escala.")
    if not weekdays:
        raise SystemExit("PARADO: indique os dias de culto em --dias.")
    (department, role), positions = split_department_rule_keys(rule["repeated_field_keys"], fields)
    source_rule = next(
        (r for r in source.get("process_quantity_fields") or [] if r.get("key") == DEPARTMENT_RULE_KEY), None
    )
    if source_rule is None:
        raise SystemExit("PARADO: Colaborador não tem o grupo de departamentos.")
    person_keys, _ = split_department_rule_keys(source_rule["repeated_field_keys"], source["additional_fields"])
    if len(person_keys) < 3:
        raise SystemExit("PARADO: Colaborador não tem o campo da disponibilidade.")
    availability = copy.deepcopy(next(f for f in source["additional_fields"] if f["key"] == person_keys[2]))
    availability.pop("field_group", None)
    new = [{**availability, "header_key": HEADER, "is_required": False}]
    options = {"weekday": weekdays, "preferred_week": SCALE_WEEKS}
    for name, key, label, field_type, collapsed in SCALE_FIELDS:
        field = {
            "key": key, "label": label, "field_type": field_type, "header_key": HEADER,
            "is_required": False, "occupation": "multiply",
        }
        if field_type == "list":
            field |= {"list_source_type": "manual", "manual_list_key": key.removeprefix("custom_"),
                      "manual_list_items": options[name], "manual_list_items_csv": ", ".join(options[name])}
        if collapsed:
            field["field_group"] = SCALE_GROUP
        new.append(field)
    keys = [field["key"] for field in new]
    if {field["key"] for field in fields} & {*keys, SCALE_GROUP}:
        raise SystemExit("PARADO: a Equipa já tem um campo com a mesma chave.")
    fields += [{"key": SCALE_GROUP, "label": "Mais opções", "field_type": "group", "header_key": HEADER,
                "is_required": False}, *new]
    for name in ("visible_fields", "process_visible_fields"):
        out[name] = [*(out.get(name) or []), *keys]
    for name in ("visible_field_headers", "process_visible_field_header_map"):
        out[name] = {**(out.get(name) or {}), **{key: HEADER for key in keys}}
    rows = out.setdefault("process_visible_field_rows", [])
    rows += [{"field_key": key, "header_key": HEADER, "display_order": order}
             for order, key in enumerate(keys, start=len(rows) + 2)]
    rule["repeated_field_keys"] = [department, role, keys[0], positions, *keys[1:]]
    rule["read_only_fields"] = [*dict.fromkeys([*(rule.get("read_only_fields") or []), keys[0]])]
    rule["scale_fields"] = {name: key for name, key, *_ in SCALE_FIELDS}
    rule["row_group_key"] = SCALE_GROUP
    return {**out, **_versions()}


def _read(session, menu_key: str, entity_id: int) -> dict | None:
    raw = session.execute(
        text("SELECT menu_config FROM sidebar_menu_settings "
             "WHERE menu_key = :menu AND entity_id = :entity AND NOT COALESCE(is_deleted, false)"),
        {"menu": menu_key, "entity": entity_id},
    ).scalar()
    return None if raw is None else json.loads(raw)


def _write(session, menu_key: str, entity_id: int, config: dict) -> None:
    done = session.execute(
        text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE menu_key = :menu AND entity_id = :entity"),
        {"config": json.dumps(config, ensure_ascii=False), "menu": menu_key, "entity": entity_id},
    ).rowcount
    if done != 1:
        raise SystemExit(f"PARADO: a gravação atingiu {done} linhas.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("acao", choices=("criar", "retirar-do-colaborador", "escala"))
    parser.add_argument("--entidade", type=int, required=True)
    parser.add_argument("--dias", default="", help="escala: dias de culto separados por vírgula")
    parser.add_argument("--gravar", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as session:
        source = _read(session, SOURCE, args.entidade)
        if source is None:
            raise SystemExit("PARADO: a entidade não tem o menu Colaborador.")
        if args.acao == "criar":
            if _read(session, TARGET, args.entidade) is not None:
                raise SystemExit("PARADO: o menu Equipa já existe.")
            ok, error, key = create_sidebar_menu_setting(session, args.entidade, "Equipa", commit=False)
            if not ok or key != TARGET:
                raise SystemExit(f"PARADO: {error or key}")
            config = team_config(source, _read(session, TARGET, args.entidade))
            _write(session, TARGET, args.entidade, config)
            print("campos:", ", ".join(field["label"] for field in config["additional_fields"][1:]))
        elif args.acao == "escala":
            team = _read(session, TARGET, args.entidade)
            if team is None:
                raise SystemExit("PARADO: crie primeiro o menu Equipa.")
            config = with_scale(team, source, [day.strip() for day in args.dias.split(",") if day.strip()])
            _write(session, TARGET, args.entidade, config)
            print("campos antes:", len(team["additional_fields"]), "depois:", len(config["additional_fields"]))
        else:
            if _read(session, TARGET, args.entidade) is None:
                raise SystemExit("PARADO: crie primeiro o menu Equipa.")
            config = without_positions(source)
            _write(session, SOURCE, args.entidade, config)
            print("campos antes:", len(source["additional_fields"]), "depois:", len(config["additional_fields"]))
        if args.gravar:
            session.commit()
            print("GRAVADO")
        else:
            session.rollback()
            print("SEM GRAVAR")


if __name__ == "__main__":
    main()
