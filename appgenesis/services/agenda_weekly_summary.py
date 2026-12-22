from __future__ import annotations

import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable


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


def _format_agenda_time(value: Any) -> str:
    if isinstance(value, time):
        return value.strftime("%H:%M")
    raw = str(value or "").strip()
    if not raw:
        return "Horário a definir"
    for pattern in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(raw, pattern).strftime("%H:%M")
        except ValueError:
            continue
    return "Horário a definir"


def _record_is_active(record: dict[str, Any]) -> bool:
    return _normalized_text(record.get("state")) == "ativo" and not bool(record.get("expired"))


def _meeting_details(record: dict[str, Any]) -> dict[str, Any] | None:
    values = record.get("values")
    if not isinstance(values, dict):
        return None
    if _normalized_text(values.get(AGENDA_MEETING_TYPE_FIELD)) != "reuniao":
        return None
    meeting_date = _parse_agenda_date(values.get(AGENDA_DATE_FIELD))
    title = str(values.get(AGENDA_TITLE_FIELD) or "").strip()
    target_department = str(values.get(AGENDA_TARGET_DEPARTMENT_FIELD) or "").strip()
    if meeting_date is None or not title or not target_department:
        return None
    return {
        "record_id": str(record.get("record_id") or "").strip(),
        "date": meeting_date,
        "time": _format_agenda_time(values.get(AGENDA_START_TIME_FIELD)),
        "title": title,
        "location": str(values.get(AGENDA_LOCATION_FIELD) or "").strip() or "Local a definir",
        "details": str(values.get(AGENDA_DETAILS_FIELD) or "").strip(),
        "department": target_department,
    }


def select_department_meetings(
    records: Iterable[dict[str, Any]],
    *,
    department_name: str,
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
        meeting = _meeting_details(record)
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
        meeting = _meeting_details(record)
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
    intro_text: str,
    weekly_window: bool = True,
) -> str:
    selected = list(meetings)
    if not selected:
        return ""
    count = len(selected)
    count_label = "reunião" if count == 1 else "reuniões"
    intro = str(intro_text or "").strip()
    lines = [intro] if intro else []
    if weekly_window:
        heading = f"Na próxima semana teremos {count} {count_label} para {department_name}:"
    elif count == 1:
        heading = f"A próxima reunião de {department_name} é:"
    else:
        heading = f"As próximas {count} {count_label} de {department_name} são:"
    lines.extend((heading, ""))
    for index, meeting in enumerate(selected, start=1):
        lines.append(f"{index}. {meeting['title']}")
        if meeting.get("details"):
            lines.append(f"   Assuntos: {meeting['details']}")
        lines.append(f"   Data: {meeting['date'].strftime('%d/%m/%Y')}")
        lines.append(f"   Horário: {meeting['time']}")
        lines.append(f"   Local: {meeting['location']}")
        if index < count:
            lines.append("")
    return "\n".join(lines).strip()


__all__ = [
    "build_department_weekly_message",
    "next_calendar_week",
    "scheduled_now",
    "select_department_meetings",
    "select_next_department_meetings",
]
