"""Escala automática: ligação aos menus e simulação (docs/specs/escala-automatica-v1.md, etapa 3).

  python -m scripts.escala_automatica_v1 configurar --menu-escala escala_de_trabalho --menu-equipa equipa
      --menu-lugares lugares_da_escala --menu-incompatibilidades incompatibilidades_da_escala
      --menu-ausencias ausencias --entidade 1 [--gravar]
  python -m scripts.escala_automatica_v1 simular --menu-escala escala_de_trabalho --departamento NOME --entidade 1
      [--inicio AAAA-MM-DD] [--sem-culto AAAA-MM-DD,...]

configurar grava menu_config["auto_scale"] do menu Escala, só com --gravar. simular mostra quem seria escolhido
em cada data e porquê: nunca grava. Os campos reconhecem-se pela fonte e pela ordem, não pelo nome.
"""

from __future__ import annotations

import argparse
import json
from datetime import date

from sqlalchemy import select, text

from appgenesis.db.session import SessionLocal
from appgenesis.models.department import Department
from appgenesis.services.auto_scale.drafts import DRAFTS_KEY, warning_lines
from appgenesis.services.auto_scale.engine import EVERY_WEEK, EXCLUSIONS, LAST_WEEK, ScaleResult, generate
from appgenesis.services.auto_scale.loader import AUTO_SCALE_KEY, LoadedScale, ScaleConfigError, load_scale_input
from appgenesis.services.dados_organizativos import DIAS_DE_CULTO_ESTRUTURA
from appgenesis.services.department_memberships import DEPARTMENT_ROLES_LIST_SOURCE
from appgenesis.services.department_people import DEPARTMENT_MEMBERS_LIST_SOURCE
from appgenesis.services.department_record_scope import is_department_field_v1
from appgenesis.services.equipa_view import team_rule

MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro"]  # como os registos já gravados; edita-se na configuração
COMMUNION = {"weekday": 6, "week": 1}  # 1.º domingo do mês, como nos scripts; edita-se na configuração


# ###################################################################################
# (1) LIGAÇÃO AOS MENUS
# ###################################################################################
def _one(items: list, what: str):
    if len(items) != 1:
        raise SystemExit(f"PARADO: esperava um só campo de {what} e encontrei {len(items)}.")
    return items[0]


def _keys(config: dict, matches) -> list[str]:
    return [field["key"] for field in config.get("additional_fields") or [] if matches(field)]


def _by_source(source: str):
    return lambda field: field.get("list_source_type") == source


def _is_date(field: dict) -> bool:
    return field.get("field_type") == "date"


def _options(config: dict, key: str) -> list[str]:
    field = next((f for f in config.get("additional_fields") or [] if f["key"] == key), {})
    items = field.get("manual_list_items") or next(
        (item.get("items") for item in config.get("process_lists") or [] if item.get("key") == field.get("list_key")), []
    )
    if not items:
        raise SystemExit(f"PARADO: o campo {key} não tem opções.")
    return [" ".join(str(item).split()) for item in items]


def _first_number(option: str) -> int | None:
    digits = ""
    for char in option:
        if char.isdigit():
            digits += char
        elif digits:
            break
    return int(digits) if digits else None


def _weekdays(options: list[str]) -> dict[str, int]:
    result = {}
    for option in options:
        found = [day for _, day, label in DIAS_DE_CULTO_ESTRUTURA if option.casefold().startswith(label.casefold())]
        result[option] = _one(found, f'dia da semana para "{option}"')
    return result


def auto_scale_config(scale: dict, team: dict, slots: dict, conflicts: dict, absences: dict, menus: dict) -> dict:
    """Configuração inicial, a partir dos menus que já existem."""
    role_source = _by_source(DEPARTMENT_ROLES_LIST_SOURCE)
    scale_fields = {
        "department": _one(_keys(scale, is_department_field_v1), "departamento na Escala"),
        "person": _one(_keys(scale, _by_source(DEPARTMENT_MEMBERS_LIST_SOURCE)), "pessoa na Escala"),
        "role": _one(_keys(scale, role_source), "função na Escala"),
        "date": _one(_keys(scale, _is_date), "data na Escala"),
    }
    lists = _keys(slots, lambda field: field.get("list_source_type") == "manual")
    shared = [key for key in lists if key in _keys(scale, lambda field: True)]
    own = [key for key in lists if key not in shared]
    if len(own) != 3 or len(shared) > 1:
        raise SystemExit("PARADO: os Lugares não têm os campos de dia, semana e quantidade.")
    weekday, week, quantity = own
    room = {"room": shared[0]} if shared else {}
    # Texto obrigatório da Escala que mais nada preenche (ex.: Período): recebe o nome do mês da data.
    texts = _keys(scale, lambda field: field.get("field_type") == "text" and field.get("is_required"))
    if len(texts) > 1:
        raise SystemExit("PARADO: a Escala tem mais do que um texto obrigatório.")
    month = {"month": texts[0], "month_names": MONTHS} if texts else {}
    weeks = {}
    for at, option in enumerate(_options(slots, week)):
        weeks[option] = EVERY_WEEK if at == 0 else _first_number(option) or LAST_WEEK
    rule = team_rule(team.get("process_quantity_fields"), team.get("additional_fields"))
    if rule is None or not rule["scale"] or not rule["availability"]:
        raise SystemExit("PARADO: a Equipa não tem a configuração da escala.")
    availability = {option: _first_number(option) for option in _options(team, rule["availability"])}
    conflict_roles = _keys(conflicts, role_source)
    if len(conflict_roles) != 2:
        raise SystemExit("PARADO: as Incompatibilidades não têm as duas funções.")
    reach = _one(_keys(conflicts, _by_source("manual")), "alcance nas Incompatibilidades")
    absence_dates = _keys(absences, _is_date)
    if not absence_dates:
        raise SystemExit("PARADO: as Ausências não têm datas.")
    return {
        "scale": {**scale_fields, **room, **month},
        "slots": {
            "menu": menus["slots"], "department": _one(_keys(slots, is_department_field_v1), "departamento nos Lugares"),
            "role": _one(_keys(slots, role_source), "função nos Lugares"),
            "weekday": weekday, "week": week, "quantity": quantity, **room,
        },
        "conflicts": {
            "menu": menus["conflicts"],
            "department": _one(_keys(conflicts, is_department_field_v1), "departamento nas Incompatibilidades"),
            "role": conflict_roles[0], "reach": reach, "other_role": conflict_roles[1],
            "same_department": _options(conflicts, reach)[0],
        },
        "absences": {"menu": menus["absences"], "start": absence_dates[0], "end": absence_dates[min(1, len(absence_dates) - 1)]},
        "availability": {option: number for option, number in availability.items() if number},
        "on_call": [option for option, number in availability.items() if not number],
        "weekdays": _weekdays(_options(slots, weekday)),
        "weeks": weeks,
        "communion": dict(COMMUNION),
    }


def _read(session, menu_key: str, entity_id: int) -> dict:
    raw = session.execute(
        text("SELECT menu_config FROM sidebar_menu_settings "
             "WHERE menu_key = :menu AND entity_id = :entity AND NOT COALESCE(is_deleted, false)"),
        {"menu": menu_key, "entity": entity_id},
    ).scalar()
    if raw is None:
        raise SystemExit(f"PARADO: a entidade não tem o menu {menu_key}.")
    return json.loads(raw)


def configure(session, *, scale_key: str, team_key: str, menus: dict, entity_id: int) -> dict:
    """Grava a ligação no menu Escala (sem commit). Só acrescenta a chave auto_scale."""
    scale = _read(session, scale_key, entity_id)
    config = auto_scale_config(
        scale, _read(session, team_key, entity_id),
        *(_read(session, menus[name], entity_id) for name in ("slots", "conflicts", "absences")), menus,
    )
    # Configurar outra vez não desliga os menus do rascunho.
    drafts = (scale.get(AUTO_SCALE_KEY) or {}).get(DRAFTS_KEY)
    if drafts:
        config[DRAFTS_KEY] = drafts
    done = session.execute(
        text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE menu_key = :menu AND entity_id = :entity"),
        {"config": json.dumps({**scale, AUTO_SCALE_KEY: config}, ensure_ascii=False), "menu": scale_key,
         "entity": entity_id},
    ).rowcount
    if done != 1:
        raise SystemExit(f"PARADO: a gravação atingiu {done} linhas.")
    return config


# ###################################################################################
# (2) SIMULAÇÃO
# ###################################################################################
def report(loaded: LoadedScale, result: ScaleResult) -> list[str]:
    names = loaded.names
    lines = [f"Departamento: {loaded.department}. Lugares: {len(result.decisions)}. Vazios: {len(result.empty)}."]
    for decision in result.decisions:
        slot = decision.slot
        where = " ".join(part for part in (slot.position, slot.room) if part)
        who = names.get(decision.person_id or 0, "(vazio)")
        lines.append(f"{slot.date:%d/%m/%Y} | {where} | {who} | {decision.reason}")
        if decision.person_id is None:
            lines += [f"    {names[person]}: {EXCLUSIONS[code]}" for person, code in decision.excluded.items()]
    return lines + [f"Aviso: {line}" for line in warning_lines(loaded, result)]


def simulate(session, *, scale_key: str, department: str, entity_id: int, start: date, closed: list[date]) -> list[str]:
    department_id = session.scalar(
        select(Department.id).where(
            Department.entity_id == entity_id, Department.name == department, Department.is_active.is_(True)
        )
    )
    if department_id is None:
        raise SystemExit("PARADO: departamento não encontrado.")
    try:
        loaded = load_scale_input(
            session, entity_id=entity_id, menu_key=scale_key, department_id=department_id, start=start,
            closed_dates=closed,
        )
    except ScaleConfigError as error:
        raise SystemExit(f"PARADO: {error}") from None
    return report(loaded, generate(loaded.data))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("acao", choices=("configurar", "simular"))
    parser.add_argument("--menu-escala", required=True)
    parser.add_argument("--entidade", type=int, required=True)
    parser.add_argument("--menu-equipa")
    parser.add_argument("--menu-lugares")
    parser.add_argument("--menu-incompatibilidades")
    parser.add_argument("--menu-ausencias")
    parser.add_argument("--departamento")
    parser.add_argument("--inicio", type=date.fromisoformat, default=date.today())
    parser.add_argument("--sem-culto", default="")
    parser.add_argument("--gravar", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as session:
        if args.acao == "simular":
            if not args.departamento:
                raise SystemExit("PARADO: indique --departamento.")
            closed = [date.fromisoformat(day.strip()) for day in args.sem_culto.split(",") if day.strip()]
            print("\n".join(simulate(
                session, scale_key=args.menu_escala, department=args.departamento, entity_id=args.entidade,
                start=args.inicio, closed=closed,
            )))
            session.rollback()
            print("SIMULAÇÃO: nada foi gravado.")
            return
        menus = {"slots": args.menu_lugares, "conflicts": args.menu_incompatibilidades, "absences": args.menu_ausencias}
        if not all([args.menu_equipa, *menus.values()]):
            raise SystemExit("PARADO: indique os menus Equipa, Lugares, Incompatibilidades e Ausências.")
        config = configure(
            session, scale_key=args.menu_escala, team_key=args.menu_equipa, menus=menus, entity_id=args.entidade
        )
        print(json.dumps(config, ensure_ascii=False, indent=2))
        if args.gravar:
            session.commit()
            print("GRAVADO")
        else:
            session.rollback()
            print("SEM GRAVAR")


if __name__ == "__main__":
    main()
