"""Mercadorias, etapa 4: relatorios e Excel. docs/specs/mercadorias-v1.md"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from appgenesis.models import SuppliesMovement
from appgenesis.modules.supplies import reports, stock
from appgenesis.modules.supplies.stock import Actor, CountInput, EntryInput, ExitInput, LineInput

from test_mercadorias_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, PROFILES, VENDEDOR, _department, _list_id, _product, client, factory,
)

URL = "/mercadorias/relatorios"
TODAY = stock.today()
OLD = TODAY - timedelta(days=60)
PERIOD = reports.Period(TODAY - timedelta(days=30), TODAY)


@pytest.fixture()
def data(factory):
    """Arroz: entraram 10, sairam 4, acerto -1. Massa: entraram 3 ha dois meses. Mais uma saida anulada."""
    with factory() as session:
        _product(session, number=1, name_key="arroz", min_stock=8).name = "Arroz"
        _product(session, number=2, name_key="massa", min_stock=3).name = "Massa"
        department = _department(session)
        department.is_active = True
        session.commit()
        actor = Actor(ADMIN, "Teste")
        leave = ExitInput(str(_list_id(session, "exit_reason")), str(department.id), TODAY.isoformat())

        def key():
            return uuid4().hex

        stock.register_entry(
            session, IGREJA, key(), EntryInput("purchase", TODAY.isoformat(), "", "20,50"), [LineInput(1, "10")], actor)
        stock.register_entry(session, IGREJA, key(), EntryInput("donation", OLD.isoformat()), [LineInput(2, "3")], actor)
        stock.register_exit(session, IGREJA, key(), leave, [LineInput(1, "4")], actor)
        voided = stock.register_exit(session, IGREJA, key(), leave, [LineInput(1, "2")], actor)
        stock.void_document(session, IGREJA, "exit", voided.number, "Engano", actor)
        stock.register_count(session, IGREJA, key(), [CountInput(1, "6", "5")], "Contagem", actor)
        session.commit()


def _summary(report):
    return {name: value for name, _, value in report.summary}


def test_os_totais_batem_com_os_movimentos(factory, data):
    with factory() as session:
        report = reports.movements_report(session, IGREJA, PERIOD)
        assert report.rows == [("Arroz", 10, 4, -1, 5)]
        assert _summary(report) == {
            "Entraram": 10, "Saíram": 4, "Acertos": -1, "Registos de entrada": 1, "Registos de saída": 1,
            "Pago em compras": Decimal("20.50")}
        always = reports.movements_report(session, IGREJA, reports.Period(OLD, TODAY))
        assert sum(row[4] for row in always.rows) == session.scalar(select(func.sum(SuppliesMovement.quantity)))
        assert sum(row[4] for row in always.rows) == _summary(reports.stock_report(session, IGREJA))["Unidades"] == 8


@pytest.mark.parametrize("group", ["motivo", "departamento"])
def test_por_motivo_e_por_departamento_so_as_saidas(factory, data, group):
    with factory() as session:
        report = reports.movements_report(session, IGREJA, PERIOD, group)
        assert [row[1] for row in report.rows] == [4]
        assert _summary(report)["Entraram"] == 10


def test_falta_comprar(factory, data):
    with factory() as session:
        # A Massa tem exatamente o minimo: nao falta.
        assert [(row[0], *row[2:]) for row in reports.missing_report(session, IGREJA).rows] == [("Arroz", 5, 8, 3)]


def test_outra_entidade_nao_ve_nada(factory, data):
    with factory() as session:
        for report in (
            reports.stock_report(session, OUTRA), reports.missing_report(session, OUTRA),
            reports.movements_report(session, OUTRA, PERIOD),
        ):
            assert report.rows == []


@pytest.mark.parametrize("query,text", [
    ("", "Massa"), ("?tab=falta-comprar", "Falta comprar"), ("?tab=movimentos", "20,50"),
    ("?tab=movimentos&ver=departamento", "Diaconato"), ("?tab=movimentos&ver=motivo", "Por motivo de saída"),
])
def test_basta_exibir_para_ver_e_transferir(client, data, monkeypatch, query, text):
    monkeypatch.setitem(PROFILES[0], "menu_origin", "mercadorias_relatorios")
    monkeypatch.setitem(PROFILES[0], "authorization_level", "v2:exibir")
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    page = client.get(f"{URL}{query}")
    assert page.status_code == 200 and text in page.text
    excel = client.get(f"{URL}/excel{query}")
    assert excel.status_code == 200 and "mercadorias-" in excel.headers["content-disposition"]
    book = load_workbook(BytesIO(excel.content))
    assert len(book.sheetnames) == 2 and book.worksheets[0].max_row >= 2


@pytest.mark.parametrize("path", ["", "/excel"])
def test_pedidos_errados(client, data, path):
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    assert client.get(f"{URL}{path}?tab=outro").status_code == 404
    assert client.get(f"{URL}{path}?tab=movimentos&de=2027-02-01&ate=2027-01-01").status_code == 422


def test_sem_acesso_ao_menu_nao_transfere(client, data):
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    assert client.get(f"{URL}/excel").status_code == 403
