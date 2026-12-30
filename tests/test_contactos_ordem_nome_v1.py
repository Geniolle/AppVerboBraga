"""Contactos: a lista vem ordenada de A-Z pelo nome (sem maiusculas nem acentos), sem nome no fim."""

from __future__ import annotations

from appgenesis.services.contactos_view import sort_by_name


def _record(record_id: str, name: str) -> dict:
    return {"record_id": record_id, "values": {"custom_nome": name} if name else {}}


def test_ordena_a_z_pelo_nome_sem_maiusculas():
    records = [_record("3", "carla"), _record("1", "Bruno"), _record("2", "ana")]

    ordered = sort_by_name(records)

    assert [r["record_id"] for r in ordered] == ["2", "1", "3"]


def test_ignora_acentos_na_ordem():
    records = [_record("1", "Zélia"), _record("2", "Élia"), _record("3", "Eduardo")]

    ordered = sort_by_name(records)

    assert [r["record_id"] for r in ordered] == ["3", "2", "1"]


def test_sem_nome_vai_para_o_fim():
    records = [_record("1", ""), _record("2", "Bruno")]

    ordered = sort_by_name(records)

    assert [r["record_id"] for r in ordered] == ["2", "1"]


def test_nomes_iguais_desempatam_pelo_id():
    records = [_record("9", "Ana"), _record("4", "Ana")]

    ordered = sort_by_name(records)

    assert [r["record_id"] for r in ordered] == ["4", "9"]
