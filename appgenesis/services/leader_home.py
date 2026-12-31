"""Blocos do Home para o líder de departamento (docs/specs/home-lider-v1.md).

O cargo "Líder" diz quem são os liderados; tudo é filtrado no servidor, por entidade ativa e
departamentos liderados.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from appgenesis.models import User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services import access_filter
from appgenesis.services import agenda_weekly_summary as agenda
from appgenesis.services.department_memberships import LEADER_ROLE
from appgenesis.services.equipa_view import load_led_memberships
from appgenesis.services.expiry_records import _menu_configs_v1
from appgenesis.services.own_records_view import list_unconfirmed_records, own_records_config
from appgenesis.services.pending_records import (
    PENDING_RULE_KEY,
    is_record_pending_v1,
    normalize_pending_rule_v1,
    record_summary_v1,
)
from appgenesis.services.process_records_service import list_process_records
from appgenesis.services.scale_absences import list_leader_absences
from appgenesis.services.scale_swaps import dia_e_data, list_department_swaps

ABSENCE_MENU_KEY = "ausencias"
# Ícone do card "A minha equipa": o do processo Meus dados (chave do menu, como no menu lateral).
TEAM_ICON_MENU_KEY = "meu_perfil"
# Ícone do card "Assiduidade equipa 14+": o do menu Frequência dos cultos.
ASSIDUIDADE_ICON_MENU_KEY = "frequencia_dos_cultos"
AHEAD_DAYS = 14
BLOCKS_CONFIG_KEY = "leader_blocks"
DEFAULT_TITLES = {
    "pendencias": "Para resolver", "presencas": "Escalas por confirmar", "trocas": "Solicitações de troca",
    "a_seguir": "Assiduidade equipa 14+", "reunioes": "Reuniões 14+", "equipa": "A minha equipa",
}


# ###################################################################################
# (0) CONFIGURAÇÃO DOS BLOCOS (menu Home: ligar/desligar, título e ordem)
# ###################################################################################
def normalize_leader_blocks_v1(menu_config: Any) -> list[dict[str, Any]]:
    """Blocos pela ordem gravada. Chaves desconhecidas saem; blocos em falta entram ligados no fim."""
    raw = (menu_config or {}).get(BLOCKS_CONFIG_KEY) if isinstance(menu_config, dict) else None
    blocks: dict[str, dict[str, Any]] = {}
    for item in raw if isinstance(raw, list) else []:
        key = str(item.get("key") or "") if isinstance(item, dict) else ""
        if key in DEFAULT_TITLES and key not in blocks:
            title = str(item.get("title") or "").strip() or DEFAULT_TITLES[key]
            blocks[key] = {"key": key, "title": title, "enabled": bool(item.get("enabled", True))}
    for key, title in DEFAULT_TITLES.items():
        blocks.setdefault(key, {"key": key, "title": title, "enabled": True})
    return list(blocks.values())


def update_leader_blocks_v1(session: Any, rows: list[dict[str, Any]]) -> tuple[bool, str]:
    """Grava a ordem (campo order), o título e o estado de cada bloco no menu Home."""
    # Há uma linha por entidade e a lida é a do owner: grava em todas, como os registos vencidos.
    menus = _menu_configs_v1(session, "home")
    if not menus:
        return False, "Menu não encontrado."
    ordered = sorted(rows, key=lambda row: int(row["order"]) if str(row.get("order") or "").isdigit() else 99)
    blocks = [
        {key: block[key] for key in ("key", "title", "enabled")}
        for block in normalize_leader_blocks_v1({BLOCKS_CONFIG_KEY: ordered})
    ]
    for menu, config in menus:
        config[BLOCKS_CONFIG_KEY] = blocks
        menu.menu_config = json.dumps(config, ensure_ascii=False)
    session.commit()
    return True, ""


# ###################################################################################
# (1) LIDERADOS
# ###################################################################################
def load_leader_team_v1(session: Any, *, entity_id: int | None, user_id: int | None) -> dict[str, Any] | None:
    """Departamentos liderados e respetivos liderados. None quando o utilizador não lidera nada.

    Uma pessoa em dois departamentos conta uma vez. Ficam de fora o próprio líder, a conta de
    suporte, pessoas eliminadas ou inativas em Contactos e vínculos ou departamentos inativos.
    """
    _, departments, rows = load_led_memberships(session, entity_id=entity_id, user_id=user_id)
    if not departments:
        return None
    people: dict[int, dict[str, Any]] = {}
    for membership, member in rows:
        person = people.setdefault(
            int(member.id),
            {
                "name": str(member.full_name or ""),
                "legacy_member_id": member.legacy_member_id,
                "departments": set(),
                "missing_availability": False,
            },
        )
        person["departments"].add(str(departments[int(membership.department_id)]))
        if not str(membership.availability or "").strip():
            person["missing_availability"] = True
    user_ids = {
        int(member_id): int(found_user_id)
        for found_user_id, member_id in session.execute(
            select(User.id, User.member_id).where(
                User.member_id.in_([p["legacy_member_id"] for p in people.values() if p["legacy_member_id"]])
            )
        ).all()
    }
    for person in people.values():
        person["user_id"] = user_ids.get(person["legacy_member_id"])
    return {"departments": sorted(str(name) for name in departments.values()), "people": list(people.values())}


# ###################################################################################
# (2) BLOCOS
# ###################################################################################
def _department_label(team: dict[str, Any], person: dict[str, Any]) -> str:
    """Nome do departamento só quando o líder tem mais do que um."""
    return ", ".join(sorted(person["departments"])) if len(team["departments"]) > 1 else ""


def _team_block(team: dict[str, Any]) -> dict[str, Any]:
    return {
        "total": len(team["people"]),
        "missing": [
            {"name": p["name"], "departments": _department_label(team, p)}
            for p in team["people"]
            if p["missing_availability"]
        ],
    }


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _absences(
    session: Any, entity_id: int, team: dict[str, Any], menu_settings: Any, today: date
) -> list[dict[str, str]] | None:
    """Ausências em curso ou a começar em AHEAD_DAYS dias. Só sai nome e período. None = datas não configuradas."""
    people = {p["user_id"]: p for p in team["people"] if p["user_id"]}
    # shortcut: início e fim = os dois primeiros campos de data do processo Ausências.
    date_keys = [
        str(field.get("key") or "").strip().lower()
        for item in menu_settings
        if str(item.get("key") or "").strip().lower() == ABSENCE_MENU_KEY
        for field in item.get("process_field_options") or []
        if str(field.get("field_type") or "").lower() == "date"
    ]
    if not date_keys:
        return None
    if not people:
        return []
    # Estado gravado, não o calculado: a regra de vencidos esconderia ausências em curso.
    rows = session.execute(
        select(ProcessRecord.created_by_user_id, ProcessRecord.values_json).where(
            ProcessRecord.entity_id == int(entity_id),
            ProcessRecord.menu_key == ABSENCE_MENU_KEY,
            ProcessRecord.state == "ativo",
            ProcessRecord.created_by_user_id.in_(people),
        )
    ).all()
    found = []
    for author_id, raw_values in rows:
        values = json.loads(raw_values or "{}")
        start = _date(values.get(date_keys[0]))
        if start is None:
            continue
        end = (_date(values.get(date_keys[1])) if len(date_keys) > 1 else None) or start
        if start > today + timedelta(days=AHEAD_DAYS) or end < today:
            continue
        person = people[author_id]
        period = f"{start:%d/%m}" if start == end else f"{start:%d/%m} a {end:%d/%m}"
        found.append((start, person["name"], period, _department_label(team, person)))
    return [{"name": name, "period": period, "departments": dept} for _, name, period, dept in sorted(found)]


def _events(records: list[dict[str, Any]], today: date, *, meetings_only: bool = False) -> list[dict[str, str]]:
    """Eventos de todos os departamentos nos próximos dias. records já vem filtrado pelo perfil de quem vê.

    meetings_only: só o tipo "Reunião" (sem os "Evento").
    """
    found = []
    for record in records:
        values = record.get("values") or {}
        if not agenda._record_is_active(record):
            continue
        if meetings_only and agenda._normalized_text(values.get(agenda.AGENDA_MEETING_TYPE_FIELD)) != "reuniao":
            continue
        when = agenda._parse_agenda_date(values.get(agenda.AGENDA_DATE_FIELD))
        title = str(values.get(agenda.AGENDA_TITLE_FIELD) or "").strip()
        target = str(values.get(agenda.AGENDA_TARGET_DEPARTMENT_FIELD) or "").strip()
        if not title or when is None or not today <= when <= today + timedelta(days=AHEAD_DAYS):
            continue
        time_text = agenda._format_agenda_time(values.get(agenda.AGENDA_START_TIME_FIELD))
        found.append((when, time_text, title, target))
    return [
        {"date": f"{when:%d/%m}", "time": time_text, "title": title, "department": target}
        for when, time_text, title, target in sorted(found)
    ]


def _pending(
    session: Any, entity_id: int, team: dict[str, Any], menu_settings: Any, visible: set[str],
    history_map: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Pendências abertas criadas por liderados. O resumo e o Abrir só nas que o perfil do líder já mostra."""
    names = {p["user_id"]: p["name"] for p in team["people"] if p["user_id"]}
    found = []
    for item in menu_settings:
        menu_key = str(item.get("key") or "").strip().lower()
        rule = normalize_pending_rule_v1((item.get("menu_config") or {}).get(PENDING_RULE_KEY))
        if not names or not rule or menu_key not in visible:
            continue
        records = [
            record
            for record in list_process_records(session, entity_id=entity_id, menu_key=menu_key)
            if record.get("created_by_user_id") in names and is_record_pending_v1(rule, record)
        ]
        if not records:
            continue
        shown = {record.get("record_id"): record for record in history_map.get(menu_key) or []}
        for record in records:
            created = _date(record.get("created_at"))
            found.append({
                "menu_key": menu_key,
                "icon_key": (item.get("menu_config") or {}).get("sidebar_icon") or "",
                "label": rule["title"] or str(item.get("label") or menu_key),
                "name": names[record["created_by_user_id"]],
                "date": f"{created:%d/%m}" if created else "",
                "detail": record_summary_v1(
                    item, shown[record["record_id"]], skip={rule["field_key"], rule["done_field_key"]}
                ) if record["record_id"] in shown else "",
                "record_id": record["record_id"],
                "section_key": record.get("section_key") or "",
                "can_open": record["record_id"] in shown,
                "tone": "amarelo",
            })
    return found


def _menu_icon(menu_settings: Any, menu_key: str) -> dict[str, str]:
    """Ícone do menu lateral de um processo; vazio se o menu não existir nesta entidade."""
    item = next((i for i in menu_settings if str(i.get("key") or "").strip().lower() == menu_key), None)
    return {
        "icon_menu_key": menu_key if item else "",
        "icon_key": ((item or {}).get("menu_config") or {}).get("sidebar_icon") or "",
    }


def _unconfirmed(
    session: Any, entity_id: int, user_id: int, team: dict[str, Any], menu_settings: Any, visible: set[str],
    history_map: dict[str, list[dict[str, Any]]], today: date, absent: set[str],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """(por confirmar e trocas solicitadas, o que o líder tem de resolver). None = não há menu de escala com resposta.

    Por resolver: quem respondeu que não e as trocas que ninguém aceitou a poucos dias da data.
    absent: escalas de quem está ausente, que o líder decide no cartão das ausências; aqui não se repetem.
    """
    menus = {str(item.get("key") or "").strip().lower(): item for item in menu_settings}
    configs = [
        item.get("menu_config") for item in menu_settings
        if (own_records_config(item.get("menu_config")) or {}).get("menu") in menus
    ]
    if not configs:
        return None, []
    many = len(team["departments"]) > 1
    refused, waiting, swaps = [], {}, []

    def _record(row: dict[str, Any]) -> dict[str, Any]:
        """Ligação ao registo. Abre só o que o perfil do líder já lhe mostra nesse menu."""
        opened = next(
            (record for record in history_map.get(row["menu_key"]) or []
             if row["menu_key"] in visible and record.get("record_id") == row["record_id"]), None,
        )
        return {
            "name": row["name"], "date": f"{row['date']:%d/%m}", "menu_key": row["menu_key"],
            "record_id": row["record_id"], "can_open": opened is not None,
            "section_key": (opened or {}).get("section_key") or "",
            "icon_key": (menus[row["menu_key"]].get("menu_config") or {}).get("sidebar_icon") or "",
        }

    for menu_config in configs:
        title = str(own_records_config(menu_config).get("title") or "").strip()
        # Perfil (função) de quem está na escala: campo "role" da escala automática desse menu.
        scale_config = (menus[own_records_config(menu_config)["menu"]].get("menu_config") or {})
        role_key = str(((scale_config.get("auto_scale") or {}).get("scale") or {}).get("role") or "")
        for row in list_unconfirmed_records(
            session, entity_id=entity_id, menu_config=menu_config, departments=team["departments"],
            viewer_user_id=user_id, today=today, role_key=role_key,
        ):
            if row["record_id"] in absent:
                continue
            day = f"{row['date']:%d/%m}"
            if not row["answer"]:
                days = waiting.setdefault((row["name"], row["department"] if many else ""), [])
                if day not in days:
                    days.append(day)
                continue
            refused.append({
                **_record(row), "answer": row["answer"], "role": row.get("role") or "", "row_icon": True,
                "label": title or str(menus[row["menu_key"]].get("label") or row["menu_key"]),
                "tone": "vermelho",
            })
        for row in list_department_swaps(
            session, entity_id=entity_id, menu_config=menu_config, departments=team["departments"], today=today,
            role_key=role_key,
        ):
            # Cor da etiqueta: amarelo enquanto um colega pode aceitar, vermelho quando já é o líder a decidir.
            tone = "vermelho" if row["urgent"] else "amarelo"
            # Quem está ausente também pede troca: aparece em Solicitações pendentes; em Para resolver não se repete.
            swaps.append({**_record(row), "date": dia_e_data(row["date"]), "role": row["role"],
                          "department": row["department"] if many else "", "tone": tone})
            if row["urgent"] and row["record_id"] not in absent:
                refused.append({**_record(row), "answer": "", "role": row["role"], "label": row["title"], "tone": tone})
    # Ícone: o processo de origem da vista (Escala de trabalho).
    source = str((own_records_config(configs[0]) or {}).get("menu") or "")
    return {
        "total": len({name for name, _ in waiting}),
        "waiting": [
            {"name": name, "department": department, "dates": ", ".join(days)}
            for (name, department), days in waiting.items()
        ],
        "swaps": swaps,
        **_menu_icon(menu_settings, source),
    }, refused


def leaderless_scale_blocks_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, sidebar_menu_settings: Any, visible_menu_keys: Any,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Escalas por confirmar ou recusadas nos departamentos sem líder, que ninguém acompanha.

    Vê quem pode Editar todos os registos do menu da escala (Condição do perfil "todos").
    """
    if entity_id is None or user_id is None:
        return []
    today = today or datetime.now(ZoneInfo("Europe/Lisbon")).date()
    menus = {str(item.get("key") or "").strip().lower(): item for item in sidebar_menu_settings}
    visible, blocks = set(visible_menu_keys or ()), []
    for item in sidebar_menu_settings:
        config = own_records_config(item.get("menu_config")) or {}
        source = config.get("menu")
        if not config.get("department") or source not in menus or source not in visible:
            continue
        scope = {"entity_id": entity_id, "user_id": user_id, "menu_key": source}
        if access_filter.record_scope_for_menu_v1(session, **scope) != "todos" or not access_filter.can_act_on_menu_v1(
            session, action="editar", **scope
        ):
            continue
        link = EntityDepartmentMembership
        led = (
            select(link.department_id)
            .join(EntityMember, (EntityMember.entity_id == link.entity_id) & (EntityMember.id == link.entity_member_id))
            .where(link.entity_id == int(entity_id), link.role_name == LEADER_ROLE, link.is_active.is_(True),
                   EntityMember.deleted_at.is_(None))
        )
        departments = list(session.scalars(select(Department.name).where(
            Department.entity_id == int(entity_id), Department.is_active.is_(True), Department.id.not_in(led),
        )))
        counts: dict[str, list[int]] = {}
        for row in list_unconfirmed_records(
            session, entity_id=entity_id, menu_config=item.get("menu_config"), departments=departments,
            viewer_user_id=None, today=today,
        ) if departments else []:
            counts.setdefault(row["department"], [0, 0])[0 if row["answer"] else 1] += 1
        if counts:
            label = str(menus[source].get("label") or source)
            blocks.append({
                "menu_key": source, "label": label, "title": label, "own": False, "leaderless": True, "columns": [],
                "icon_key": (menus[source].get("menu_config") or {}).get("sidebar_icon") or "",
                "rows": [
                    {"record_id": "", "section_key": "", "cells": [], "department": name, "refused": refused,
                     "waiting": waiting}
                    for name, (refused, waiting) in sorted(counts.items())
                ],
            })
    return blocks


def refused_pending_blocks_v1(leader_home: dict[str, Any] | None) -> list[dict[str, Any]]:
    """As trocas por fazer, no formato das pendências: entram no sino e, com o bloco desligado, num card do Home."""
    blocks: dict[tuple[str, str], dict[str, Any]] = {}
    for row in (leader_home or {}).get("refused", []):
        if not row["can_open"]:
            continue
        block = blocks.setdefault((row["menu_key"], row["label"]), {
            "menu_key": row["menu_key"], "label": row["label"], "title": row["label"], "icon_key": row["icon_key"],
            "own": False, "columns": [], "rows": [],
        })
        block["rows"].append({
            "record_id": row["record_id"], "section_key": row["section_key"],
            # A resposta fica no fim: o sino não a mostra, o título já diz o assunto.
            "cells": [row["name"], row["date"], row["answer"]],
        })
    return list(blocks.values())


def dedupe_pending_blocks_v1(
    pending_blocks: list[dict[str, Any]], leader_home: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Cards de pendências do Home sem os registos já listados no bloco do líder (o sino não muda)."""
    shown = {
        (row["menu_key"], row["record_id"])
        for block in (leader_home or {}).get("blocks", [])
        if block["key"] == "pendencias"
        for row in block["rows"]
    }
    result = []
    for block in pending_blocks:
        if block.get("bell_only"):
            continue
        rows = [row for row in block["rows"] if (block["menu_key"], row["record_id"]) not in shown]
        if rows:
            result.append({**block, "rows": rows})
    return result


def build_leader_home_v1(
    session: Any,
    *,
    entity_id: int | None,
    user_id: int | None,
    visible_menu_keys: Any = (),
    sidebar_menu_settings: Any = (),
    history_map: dict[str, list[dict[str, Any]]] | None = None,
    today: date | None = None,
) -> dict[str, Any] | None:
    team = load_leader_team_v1(session, entity_id=entity_id, user_id=user_id)
    if team is None:
        return None
    today = today or datetime.now(ZoneInfo("Europe/Lisbon")).date()
    visible = set(visible_menu_keys or ())
    home_config = next(
        (item.get("menu_config") for item in sidebar_menu_settings
         if str(item.get("key") or "").strip().lower() == "home"),
        None,
    )
    absences = list_leader_absences(
        session, entity_id=entity_id, user_id=user_id, menu_settings=sidebar_menu_settings,
        history_map=history_map, visible=visible,
    )
    unconfirmed, refused = _unconfirmed(
        session, entity_id, user_id, team, sidebar_menu_settings, visible, history_map or {}, today,
        {place["record_id"] for absence in absences for place in absence["places"]},
    )
    blocks = []
    config_blocks = normalize_leader_blocks_v1(home_config)
    waiting_block = next(block for block in config_blocks if block["key"] == "presencas")
    for block in config_blocks:
        if not block["enabled"]:
            continue
        key = block["key"]
        if key == "pendencias":
            # Primeiro as trocas: têm data marcada.
            data = {"rows": [
                *refused, *_pending(session, entity_id, team, sidebar_menu_settings, visible, history_map or {}),
            ]}
        elif key == "presencas":
            # Sem cartão próprio: vai como subsecção de "A minha equipa" (ver equipa).
            continue
        elif key == "trocas":
            # Troca de escala, não é assiduidade: cartão à parte, sempre amarelo, com o ícone da Escala de trabalho.
            # A troca urgente já está no cartão vermelho: não se repete aqui. Sem o bloco de pendências, o cartão
            # vermelho só mostra o que o líder pode abrir; o resto continua aqui.
            pending_on = any(item["key"] == "pendencias" and item["enabled"] for item in config_blocks)
            in_red = {(row["menu_key"], row["record_id"]) for row in refused if pending_on or row["can_open"]}
            rows = [
                row for row in (unconfirmed or {}).get("swaps", [])
                if (row["menu_key"], row["record_id"]) not in in_red
            ]
            if not rows:
                continue
            data = {
                "rows": rows,
                "icon_menu_key": unconfirmed["icon_menu_key"], "icon_key": unconfirmed["icon_key"],
            }
        elif key == "equipa":
            data = {**_team_block(team), **_menu_icon(sidebar_menu_settings, TEAM_ICON_MENU_KEY)}
            # Subsecção "Aguardando confirmação" (título do bloco presencas), se o bloco estiver ligado.
            data["waiting_title"] = waiting_block["title"]
            data["waiting"] = unconfirmed["waiting"] if waiting_block["enabled"] and unconfirmed is not None else None
        elif key == "reunioes":
            # Só reuniões (tipo "Reunião"), sem os eventos. history_map já vem filtrado pela Condição do perfil.
            records = (history_map or {}).get("agenda") or [] if "agenda" in visible else []
            # Ícone do menu Agenda, como os outros cartões de processo.
            data = {"events": _events(records, today, meetings_only=True), **_menu_icon(sidebar_menu_settings, "agenda")}
        else:
            # Assiduidade: só ausências (a Agenda fica no bloco Reuniões 14+).
            data = {
                "absences": _absences(session, entity_id, team, sidebar_menu_settings, today),
                **_menu_icon(sidebar_menu_settings, ASSIDUIDADE_ICON_MENU_KEY),
            }
        blocks.append({"key": key, "title": block["title"], **data})
    if not blocks and not refused and not absences:
        return None
    return {"departments": team["departments"], "blocks": blocks, "refused": refused, "absences": absences}
