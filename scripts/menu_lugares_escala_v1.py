"""Menu Lugares da escala e opção de acumular funções (docs/specs/escala-automatica-v1.md, 4.2 e 4.3).

  python -m scripts.menu_lugares_escala_v1 --menu-escala escala_de_trabalho --menu-equipa equipa --entidade 1 [--gravar]

  python -m scripts.menu_lugares_escala_v1 --acumular --entidade 1 [--gravar]
  python -m scripts.menu_lugares_escala_v1 --rascunho --menu-escala escala_de_trabalho --entidade 1 [--gravar]
  python -m scripts.menu_lugares_escala_v1 --minhas-escalas --menu-escala escala_de_trabalho --entidade 1 [--gravar]

--acumular acrescenta a cada função, em Definições > Departamentos, com quem se acumula na mesma data. Não marca
nenhuma: isso é dado de cada departamento.
--rascunho cria antes os menus Gerar escala e Rascunho da escala (secção 7) e liga-os à Escala, que já tem de
estar configurada com scripts/escala_automatica_v1.py.
--minhas-escalas cria o menu Minhas Escalas (docs/specs/minhas-escalas-v1.md) na entidade Owner, em Geral e para todas as
entidades, e acrescenta o campo Presença à Escala da entidade indicada.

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
from appgenesis.services.auto_scale.drafts import AUTO_SCALE_MENU_KEY, DRAFTS_KEY
from appgenesis.services.auto_scale.loader import AUTO_SCALE_KEY
from appgenesis.services.department_memberships import DEPARTMENT_ROLES_LIST_SOURCE
from appgenesis.services.department_people import DEPARTMENT_MEMBERS_LIST_SOURCE
from appgenesis.services.department_record_scope import is_department_field_v1
from appgenesis.services.own_records_view import ANSWER_FIELD_KEY, OWN_RECORDS_VIEW_KEY
from appgenesis.services.process_settings.normalizers import MENU_VISIBILITY_SCOPES, active_owner_entity_id_v1
from appgenesis.services.process_settings.subsequent_field_service import normalize_menu_process_subsequent_fields

SLOTS_LABEL = "Lugares da escala"
RUNS_LABEL, ITEMS_LABEL = "Gerar escala", "Rascunho da escala"
OWN_LABEL, OWN_TAB = "Minhas Escalas", "Atribuídos a mim"
SHARED_SECTION = "geral"
ANSWERS = {"Confirmada": "verde", "Não posso": "vermelho"}
EVERY_WEEK = "Todas"
QUANTITIES = [str(number) for number in range(1, 11)]
# Por ordem: nunca, só com funções do mesmo departamento, com qualquer uma que também acumule.
SHARING_OPTIONS = ["Não acumula", "Só no mesmo departamento", "Pode acumular"]
RUN_OPTIONS = {"draft": "Calcular o rascunho", "publish": "Publicar na Escala", "undo": "Anular a publicação"}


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


def _draft_menu(config: dict, scale_key: str, *, optional: set[str], locked: dict[str, str], columns: list[str],
                narrow: set[str], server: frozenset[str] = frozenset()) -> dict:
    """locked = {campo só de leitura: campo que, preenchido no registo gravado, o bloqueia}.

    narrow: colunas que ficam também em ecrãs estreitos. Os textos do servidor (os longos e server) escondem-se vazios.
    """
    for field in config["additional_fields"]:
        if field["key"] in optional:
            field["is_required"] = False
        if field["field_type"] == "longtext" or field["key"] in server:
            field["visible_when"] = {"trigger_field": field["key"], "operator": "is_not_empty", "trigger_value": ""}
    config["subsequent_fields"] = normalize_menu_process_subsequent_fields([
        {"trigger_field": trigger, "field_key": key, "operator": "is_not_empty", "target_type": "field",
         "effect": "readonly"} for key, trigger in locked.items()
    ])
    config["process_list_config"]["columns"] = [
        {"field_key": key, "source_kind": "field", "always_visible": key in narrow, "responsive_priority": at}
        for at, key in enumerate(columns)
    ]
    config["process_list_config"]["include_remaining_fields"] = False
    config["list_actions_off"] = {config["additional_fields"][0]["key"]: ["copiar", "eliminar"]}
    config[AUTO_SCALE_MENU_KEY] = scale_key
    return config


def runs_config(scale: dict, base: dict, scale_key: str) -> tuple[dict, dict]:
    """(menu Gerar escala, ligação dos campos). Guardar calcula o rascunho, publica-o ou anula a publicação."""
    department, _, _ = _source_fields(scale)
    keys = {
        "department": department["key"], "start": "custom_a_partir_de", "closed": "custom_datas_sem_culto",
        "action": "custom_ao_guardar", "status": "custom_situacao", "summary": "custom_resumo",
    }
    action, actions = _manual_list(keys["action"], "Ao guardar", list(RUN_OPTIONS.values()))
    fields = [
        department,
        {"key": keys["start"], "label": "A partir de", "field_type": "date"},
        {"key": keys["closed"], "label": "Datas sem culto (dia/mês/ano)", "field_type": "text"},
        action,
        {"key": keys["status"], "label": "Situação", "field_type": "text"},
        {"key": keys["summary"], "label": "Resumo", "field_type": "longtext"},
    ]
    config = _menu_config(
        base, scale, singular="Pedido", plural="Pedidos", icon="event", fields=fields, lists=[actions], rules=[],
        unique=[department["key"]],
    )
    return _draft_menu(
        config, scale_key, optional={keys["closed"], keys["action"], keys["status"], keys["summary"]},
        locked={department["key"]: keys["start"], keys["status"]: keys["start"], keys["summary"]: keys["start"]},
        columns=[department["key"], keys["start"], keys["status"], keys["closed"]],
        narrow={department["key"], keys["start"]}, server=frozenset({keys["status"]}),
    ), {**keys, "options": dict(RUN_OPTIONS)}


def items_config(scale: dict, base: dict, scale_key: str) -> tuple[dict, dict]:
    """(menu Rascunho da escala, ligação dos campos). Só se mudam a pessoa e Fixar."""
    department, role, slot_fields = _source_fields(scale)
    person = _find(
        scale.get("additional_fields") or [],
        lambda field: field.get("list_source_type") == DEPARTMENT_MEMBERS_LIST_SOURCE,
        "a Escala não tem um só campo com a fonte Pessoas do mesmo departamento.",
    )
    day = _find(
        scale.get("additional_fields") or [], lambda field: field.get("field_type") == "date",
        "a Escala não tem um só campo de data.",
    )
    room = slot_fields[0] if slot_fields else None

    def fixed_text(field: dict) -> dict:
        # Texto, e não lista: a função e a sala vêm do lugar e não mudam com a pessoa.
        return {"key": field["key"], "label": field["label"], "field_type": "text"}

    keys = {
        "department": department["key"], "date": day["key"], "role": role["key"],
        **({"room": room["key"]} if room else {}), "person": person["key"], "locked": "custom_fixar",
        "reason": "custom_motivo", "candidates": "custom_outros_candidatos", "excluded": "custom_quem_ficou_de_fora",
    }
    fields = [
        {"key": day["key"], "label": day["label"], "field_type": "date"},
        fixed_text(role), *([fixed_text(room)] if room else []), person,
        {"key": keys["locked"], "label": "Fixar", "field_type": "flag", "keep_order": True}, department,
        {"key": keys["reason"], "label": "Motivo", "field_type": "longtext"},
        {"key": keys["candidates"], "label": "Outros candidatos, por ordem", "field_type": "longtext"},
        {"key": keys["excluded"], "label": "Quem ficou de fora", "field_type": "longtext"},
    ]
    config = _menu_config(
        base, scale, singular="Lugar", plural="Lugares", icon="event", fields=fields, lists=[], rules=[],
        unique=[],
    )
    free = {keys["person"], keys["locked"]}
    return _draft_menu(
        config, scale_key,
        optional={keys[name] for name in ("room", "person", "locked", "reason", "candidates", "excluded") if name in keys},
        # O departamento é bloqueado pela data, e os outros por ele.
        locked={key: day["key"] if key == department["key"] else department["key"]
                for key in keys.values() if key not in free},
        columns=[keys[name] for name in ("date", "role", "room", "person", "locked", "department") if name in keys],
        narrow={keys["date"], keys["role"], keys["person"]},
    ), {**keys, "section": config["additional_fields"][0]["key"]}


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
    """Cria o menu Lugares (sem commit) e devolve {chave: configuração}."""
    scale, team = _read(session, scale_key, entity_id), _read(session, team_key, entity_id)
    return dict((_create(session, SLOTS_LABEL, entity_id, lambda base: slots_config(scale, team, base)),))


def sharing_config(departments: dict) -> dict:
    """Configuração de Departamentos com mais um campo na linha de cada função."""
    config = copy.deepcopy(departments)
    rules = [r for r in config.get("process_quantity_fields") or [] if r.get("header_key") == "custom_departamentos"]
    if len(rules) != 1:
        raise SystemExit("PARADO: Departamentos não tem um só grupo de funções.")
    rule = rules[0]
    if len(rule["repeated_field_keys"]) != 1:
        raise SystemExit("PARADO: o grupo de funções já tem mais do que um campo.")
    field, options = _manual_list("custom_acumular_no_mesmo_dia", "Acumula no mesmo dia?", SHARING_OPTIONS)
    rule["repeated_field_keys"].append(field["key"])
    _add_field(config, {**field, "occupation": "multiply"}, options, rule["header_key"])
    return config


def _add_field(config: dict, field: dict, options: dict, header: str) -> None:
    """Acrescenta um campo opcional no fim da aba."""
    key = field["key"]
    config["additional_fields"].append({**field, "header_key": header, "is_required": False})
    config["process_lists"] = [*(config.get("process_lists") or []), options]
    for name in ("visible_fields", "process_visible_fields"):
        config[name] = [*(config.get(name) or []), key]
    for name in ("visible_field_headers", "process_visible_field_header_map"):
        config[name] = {**(config.get(name) or {}), key: header}
    rows = config.get("process_visible_field_rows") or []
    order = max((int(row.get("display_order") or 0) for row in rows), default=0) + 1
    config["process_visible_field_rows"] = [*rows, {"field_key": key, "header_key": header, "display_order": order}]


def own_scales_config(scale: dict, base: dict, scale_key: str) -> tuple[dict, dict]:
    """(menu Minhas Escalas, Escala com o campo Presença)."""
    department, role, slot_fields = _source_fields(scale)
    person = _find(
        scale["additional_fields"], lambda field: field.get("list_source_type") == DEPARTMENT_MEMBERS_LIST_SOURCE,
        "a Escala não tem um só campo com a fonte Pessoas do mesmo departamento.",
    )
    day = _find(
        scale["additional_fields"], lambda field: field.get("field_type") == "date",
        "a Escala não tem um só campo de data.",
    )
    answer, answers = _manual_list("custom_presenca", "Presença", list(ANSWERS))
    if scale.get(ANSWER_FIELD_KEY) or any(field["key"] == answer["key"] for field in scale["additional_fields"]):
        raise SystemExit("PARADO: a Escala já tem o campo Presença.")
    answer["list_badge_rules"] = [
        {"operator": "equals", "value": value, "color": color} for value, color in ANSWERS.items()
    ]
    # Texto, e não lista: só se mostram, e as listas da Escala levariam nomes de outras pessoas.
    shown = [{"key": f["key"], "label": f["label"], "field_type": "text"} for f in (department, role, *slot_fields)]
    config = _menu_config(
        base, scale, singular="Escala", plural=OWN_TAB, icon="event", lists=[answers], rules=[], unique=[],
        fields=[{"key": day["key"], "label": day["label"], "field_type": "date"}, *shown, answer],
    )
    slot_keys = {field["key"] for field in slot_fields}
    for field in config["additional_fields"]:
        field["is_required"] = field["key"] == answer["key"]
        if field["key"] in slot_keys:
            field["visible_when"] = {"trigger_field": field["key"], "operator": "is_not_empty", "trigger_value": ""}
    config["subsequent_fields"] = []
    config["process_list_config"]["state_enabled"] = False
    # A data e a resposta ficam também em ecrãs estreitos.
    config["process_list_config"]["columns"] = [
        {"field_key": field["key"], "source_kind": "field", "always_visible": field["key"] in {day["key"], answer["key"]},
         "responsive_priority": at}
        for at, field in enumerate(config["additional_fields"][1:])
    ]
    config["process_list_config"]["include_remaining_fields"] = False
    config["list_actions_off"] = {config["additional_fields"][0]["key"]: ["copiar", "eliminar"]}
    # Menu de Geral: é do Owner e aparece em todas as entidades, seja qual for a secção da Escala.
    config["sidebar_section"], config["visibility_scopes"] = SHARED_SECTION, list(MENU_VISIBILITY_SCOPES)
    config[OWN_RECORDS_VIEW_KEY] = {
        "menu": scale_key, "person": person["key"], "date": day["key"], "department": department["key"],
        "answer": answer["key"], "confirmed": next(iter(ANSWERS)), "title": "Confirmação de escala",
        "swap": {"title": "Solicitação de troca", "leader_days": 7},
    }
    source = copy.deepcopy(scale)
    _add_field(source, copy.deepcopy(answer), copy.deepcopy(answers), scale["visible_field_headers"][day["key"]])
    source[ANSWER_FIELD_KEY] = {"field": answer["key"], "resets_with": [person["key"], day["key"]]}
    return config, source


def create_sharing_field(session, *, entity_id: int) -> dict:
    """Acrescenta a opção de acumular a cada função (sem commit). Só muda a configuração própria da entidade."""
    config = sharing_config(_read(session, "sessoes", entity_id))
    _write(session, "sessoes", entity_id, config)
    return config


def _write(session, menu_key: str, entity_id: int, config: dict) -> None:
    done = session.execute(
        text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE menu_key = :menu AND entity_id = :entity"),
        {"config": json.dumps(config, ensure_ascii=False), "menu": menu_key, "entity": entity_id},
    ).rowcount
    if done != 1:
        raise SystemExit(f"PARADO: a gravação atingiu {done} linhas.")


def _create(session, label: str, entity_id: int, build) -> tuple[str, dict]:
    ok, error, key = create_sidebar_menu_setting(session, entity_id, label, commit=False)
    if not ok:
        raise SystemExit(f"PARADO: {label}: {error}")
    config = build(_read(session, key, entity_id))
    _write(session, key, entity_id, config)
    return key, config


def create_draft_menus(session, *, scale_key: str, entity_id: int) -> dict[str, dict]:
    """Cria Gerar escala e Rascunho da escala e liga-os ao menu Escala (sem commit)."""
    scale = _read(session, scale_key, entity_id)
    if not scale.get(AUTO_SCALE_KEY):
        raise SystemExit("PARADO: ligue primeiro a Escala com scripts/escala_automatica_v1.py configurar.")
    created, links = {}, {}
    for name, label, build in (("runs", RUNS_LABEL, runs_config), ("items", ITEMS_LABEL, items_config)):
        def _build(base: dict) -> dict:
            config, links[name] = build(scale, base, scale_key)
            return config

        key, config = _create(session, label, entity_id, _build)
        links[name]["menu"] = key
        created[key] = config
    scale[AUTO_SCALE_KEY][DRAFTS_KEY] = links
    _write(session, scale_key, entity_id, scale)
    return created


def create_own_scales_menu(session, *, scale_key: str, entity_id: int) -> dict[str, dict]:
    """Cria Minhas Escalas na entidade Owner e acrescenta a Presença à Escala da entidade (sem commit)."""
    scale = _read(session, scale_key, entity_id)
    owner_id = active_owner_entity_id_v1(session)
    if owner_id is None:
        raise SystemExit("PARADO: não há entidade Owner ativa.")
    if session.execute(
        text("SELECT 1 FROM sidebar_menu_settings WHERE menu_label = :label AND NOT COALESCE(is_deleted, false)"),
        {"label": OWN_LABEL},
    ).first():
        raise SystemExit(f"PARADO: o menu {OWN_LABEL} já existe.")
    changed = {}

    def _build(base: dict) -> dict:
        config, changed["scale"] = own_scales_config(scale, base, scale_key)
        return config

    key, config = _create(session, OWN_LABEL, owner_id, _build)
    _write(session, scale_key, entity_id, changed["scale"])
    return {key: config, scale_key: changed["scale"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--menu-escala")
    parser.add_argument("--menu-equipa")
    parser.add_argument("--rascunho", action="store_true")
    parser.add_argument("--acumular", action="store_true")
    parser.add_argument("--minhas-escalas", action="store_true")
    parser.add_argument("--entidade", type=int, required=True)
    parser.add_argument("--gravar", action="store_true")
    args = parser.parse_args()
    if not args.acumular and not (args.menu_escala and (args.rascunho or args.minhas_escalas or args.menu_equipa)):
        parser.error("indique --menu-escala com --menu-equipa, --rascunho ou --minhas-escalas, ou só --acumular")
    with SessionLocal() as session:
        if args.acumular:
            fields = create_sharing_field(session, entity_id=args.entidade)["additional_fields"]
            created = {"sessoes": {"additional_fields": fields[-2:]}}
        elif args.minhas_escalas:
            created = create_own_scales_menu(session, scale_key=args.menu_escala, entity_id=args.entidade)
        elif args.rascunho:
            created = create_draft_menus(session, scale_key=args.menu_escala, entity_id=args.entidade)
        else:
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
