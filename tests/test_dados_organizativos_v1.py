from __future__ import annotations

import json

from appgenesis.services import dados_organizativos as do


class _FakeSession:
    def __init__(self, stored: str | None = None) -> None:
        self.stored = stored
        self.writes: list[dict] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        if "INSERT INTO entity_menu_data" in sql:
            self.writes.append(params)
            self.stored = params["data"]
            return None

        class _Result:
            def __init__(self, value):
                self._value = value

            def scalar_one_or_none(self):
                return self._value

        return _Result(self.stored)


def test_normalize_keeps_only_allowed_days_in_week_order():
    raw = ["Domingo", "Segunda", "Inválido", "Segunda", " Sábado "]
    assert do.normalize_dias_de_culto_v1(raw) == ["Segunda", "Sábado", "Domingo"]


def test_normalize_handles_empty_and_none():
    assert do.normalize_dias_de_culto_v1(None) == []
    assert do.normalize_dias_de_culto_v1([]) == []


def test_save_then_get_round_trip():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1000, ["Domingo", "Quarta"], calendario_ativo=True)
    assert json.loads(session.writes[0]["data"]) == {
        "calendario_ativo": True,
        "dias_de_culto": ["Quarta", "Domingo"],
    }
    assert do.get_dados_organizativos_v1(session, 1000) == {
        "calendario_ativo": True,
        "dias_de_culto": ["Quarta", "Domingo"],
    }


def test_save_with_calendar_off_clears_days():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1000, ["Domingo", "Quarta"], calendario_ativo=False)
    assert do.get_dados_organizativos_v1(session, 1000) == {
        "calendario_ativo": False,
        "dias_de_culto": [],
    }


def test_entity_work_days_empty_when_calendar_inactive():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1000, ["Segunda"], calendario_ativo=False)
    assert do.entity_work_days_v1(session, 1000) == []


def test_entity_work_days_returned_when_calendar_active():
    session = _FakeSession()
    do.save_dados_organizativos_v1(session, 1000, ["Segunda", "Quinta"], calendario_ativo=True)
    assert do.entity_work_days_v1(session, 1000) == ["Segunda", "Quinta"]


def test_get_without_stored_value_returns_empty_list():
    assert do.get_dados_organizativos_v1(_FakeSession(), 1000) == {
        "calendario_ativo": False,
        "dias_de_culto": [],
    }


def test_get_ignores_corrupted_stored_value():
    assert do.get_dados_organizativos_v1(_FakeSession("[1, 2]"), 1000) == {
        "calendario_ativo": False,
        "dias_de_culto": [],
    }
