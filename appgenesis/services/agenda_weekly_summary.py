from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable


################################################################################
# (1) VALORES INICIAIS EDITÁVEIS POR ENTIDADE
################################################################################

DEFAULT_MEETING_TYPE = "Reunião"
SUMMARY_DEFAULTS = {
    "weekly_one": "Na próxima semana teremos {quantidade} reunião para {departamento}:",
    "weekly_many": "Na próxima semana teremos {quantidade} reuniões para {departamento}:",
    "preview_one": "A próxima reunião de {departamento} é:",
    "preview_many": "As próximas {quantidade} reuniões de {departamento} são:",
    "item_text": "{numero}. {titulo}\n   Assuntos: {assuntos}\n   Data: {data}\n   Horário: {hora}\n   Local: {local}",
    "missing_time": "Horário a definir",
    "missing_location": "Local a definir",
}


def render_summary_text(pattern, values):
    return re.sub(r"\{(\w+)\}", lambda m: str(values[m[1]]), pattern)


AGENDA_MEETING_TYPE_FIELD = "custom_tipo_de_agendamento"
AGENDA_TITLE_FIELD = "custom_titulo_da_agenda"
AGENDA_DATE_FIELD = "custom_data_do_agendamento"
AGENDA_START_TIME_FIELD = "custom_hora_de_inicio"
AGENDA_LOCATION_FIELD = "custom_localizacao"
AGENDA_DETAILS_FIELD = "custom_detalhes_do_agendamento"
AGENDA_TARGET_DEPARTMENT_FIELD = "custom_departamento_alvo"


def _normalized_text(value: Any) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value or ""))
    return " ".join("".join(char for char in decomposed if not unicodedata.combining(char)).casefold().split())


def _parse_agenda_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw[:10], pattern).date()
        except ValueError:
            continue
    return None


def _format_agenda_time(value: Any, fallback: str = SUMMARY_DEFAULTS["missing_time"]) -> str:
    if isinstance(value, time):
        return value.strftime("%H:%M")
    raw = str(value or "").strip()
    if not raw:
        return fallback
    for pattern in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(raw, pattern).strftime("%H:%M")
        except ValueError:
            continue
    return fallback


def _record_is_active(record: dict[str, Any]) -> bool:
    return _normalized_text(record.get("state")) == "ativo" and not bool(record.get("expired"))


def _meeting_details(record: dict[str, Any], config) -> dict[str, Any] | None:
    values = record.get("values")
    if not isinstance(values, dict):
        return None
    sources = config.get("agenda_sources", {})
    wanted = _normalized_text(config.get("meeting_type", DEFAULT_MEETING_TYPE))
    if not wanted or _normalized_text(values.get(sources.get(AGENDA_MEETING_TYPE_FIELD, AGENDA_MEETING_TYPE_FIELD))) != wanted:
        return None
    texts = {**SUMMARY_DEFAULTS, **config}
    meeting_date = _parse_agenda_date(values.get(sources.get(AGENDA_DATE_FIELD, AGENDA_DATE_FIELD)))
    title = str(values.get(sources.get(AGENDA_TITLE_FIELD, AGENDA_TITLE_FIELD)) or "").strip()
    target_department = str(values.get(sources.get(AGENDA_TARGET_DEPARTMENT_FIELD, AGENDA_TARGET_DEPARTMENT_FIELD)) or "").strip()
    if meeting_date is None or not title or not target_department:
        return None
    return {
        "record_id": str(record.get("record_id") or "").strip(),
        "date": meeting_date,
        "time": _format_agenda_time(values.get(sources.get(AGENDA_START_TIME_FIELD, AGENDA_START_TIME_FIELD)), texts["missing_time"]),
        "title": title,
        "location": str(values.get(sources.get(AGENDA_LOCATION_FIELD, AGENDA_LOCATION_FIELD)) or "").strip() or texts["missing_location"],
        "details": str(values.get(sources.get(AGENDA_DETAILS_FIELD, AGENDA_DETAILS_FIELD)) or "").strip(),
        "department": target_department,
    }


def select_department_meetings(
    records: Iterable[dict[str, Any]],
    *,
    department_name: str,
    config: dict[str, Any] | None = None,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """Select active Agenda meetings for one target department and inclusive date range."""
    wanted_department = _normalized_text(department_name)
    if not wanted_department or end_date < start_date:
        return []
    selected: list[dict[str, Any]] = []
    for record in records:
        if not _record_is_active(record):
            continue
        meeting = _meeting_details(record, config or {})
        if meeting is None:
            continue
        if meeting["department"].casefold() != department_name.strip().casefold():
            continue
        if start_date <= meeting["date"] <= end_date:
            selected.append(meeting)
    return sorted(selected, key=lambda meeting: (meeting["date"], meeting["time"], meeting["title"].casefold()))


def scheduled_now(settings, now):
    return (settings.get("scheduled_enabled") and settings.get("scheduled_recipient")
            and now.weekday() == settings["weekday"] and now.strftime("%H:%M") == settings["send_time"])


def next_calendar_week(today: date) -> tuple[date, date]:
    """Return next Monday through Sunday, inclusive, for a Sunday announcement."""
    days_until_monday = (7 - today.weekday()) % 7
    if days_until_monday == 0:
        days_until_monday = 7
    start = today + timedelta(days=days_until_monday)
    return start, start + timedelta(days=6)


def select_next_department_meetings(
    records: Iterable[dict[str, Any]],
    *,
    department_name: str,
    config: dict[str, Any] | None = None,
    today: date,
    limit: int = 3,
    current_time: time | None = None,
) -> list[dict[str, Any]]:
    """Select the next meetings for a test preview, without the weekly date window."""
    if limit <= 0:
        return []
    selected: list[dict[str, Any]] = []
    if not department_name:
        return []
    for record in records:
        if not _record_is_active(record):
            continue
        meeting = _meeting_details(record, config or {})
        if meeting is None or meeting["department"].casefold() != department_name.strip().casefold():
            continue
        if current_time is not None and meeting["date"] == today:
            try:
                if time.fromisoformat(meeting["time"]) <= current_time:
                    continue
            except ValueError:
                continue
        if meeting["date"] >= today:
            selected.append(meeting)
    return sorted(selected, key=lambda meeting: (meeting["date"], meeting["time"], meeting["title"].casefold()))[:limit]


def build_department_weekly_message(
    meetings: Iterable[dict[str, Any]],
    *,
    department_name: str,
    config: dict[str, Any] | None = None,
    intro_text: str,
    weekly_window: bool = True,
) -> str:
    selected = list(meetings)
    if not selected:
        return ""
    count = len(selected)
    texts = {**SUMMARY_DEFAULTS, **(config or {})}
    key = ("weekly" if weekly_window else "preview") + ("_one" if count == 1 else "_many")
    variables = texts.get("summary_variables", {})
    heading = render_summary_text(texts[key], {**variables, "quantidade": count, "departamento": department_name})
    intro = str(intro_text or "").strip()
    if variables:
        intro = re.sub(r"\{(custom_\w+)\}", lambda m: variables[m[1]], intro)
    lines = [intro, heading] if intro else [heading]
    for index, meeting in enumerate(selected, start=1):
        values = {
            **variables,
            "numero": index, "titulo": meeting["title"], "assuntos": meeting.get("details", ""),
            "data": meeting["date"].strftime("%d/%m/%Y"), "hora": meeting["time"], "local": meeting["location"],
        }
        lines.append("")
        for line in texts["item_text"].splitlines():
            if "{assuntos}" in line and not values["assuntos"]:
                if not any("{" + k + "}" in line for k in values if k != "assuntos"):
                    continue
            lines.append(render_summary_text(line, values))
    return "\n".join(lines).strip()


__all__ = [
    "build_department_weekly_message",
    "next_calendar_week",
    "scheduled_now",
    "select_department_meetings",
    "select_next_department_meetings",
]
