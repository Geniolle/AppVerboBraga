"""Livraria, etapa 7A: os relatorios batem com a caixa e com os movimentos. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from appgenesis.models import (
    BookstoreList, BookstoreProduct, BookstoreSale, BookstoreSaleLine, BookstoreSalePayment, BookstoreStockMovement,
)
from appgenesis.modules.bookstore import cash as cash_service
from appgenesis.modules.bookstore import reports as service
from appgenesis.modules.bookstore.catalog import CatalogError

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, IGREJA, OUTRA, SEM_PERFIL, VENDEDOR, client, factory,
)
from test_livraria_credito_v1 import _credit, _receive, people  # noqa: F401 - people e fixture automatica
from test_livraria_pos_v1 import (  # noqa: F401 - seller e fixture
    CARD, CASH, MBWAY, _call, _done, _enter, _sell, _void, seller,
)

URL = "/livraria/relatorios"
D = Decimal


def _summary(report):
    return {label: value for label, _, value in report.summary}


def _move(factory, number, days):
    """Passa a venda, a anulacao da caixa e os pagamentos para outro dia."""
    with factory() as session:
        sale = session.scalars(select(BookstoreSale).where(BookstoreSale.number == number)).one()
        sale.sold_at -= timedelta(days=days)
        for payment in session.scalars(select(BookstoreSalePayment).where(BookstoreSalePayment.sale_id == sale.id)):
            payment.paid_at -= timedelta(days=days)
        session.commit()


@pytest.fixture()
def month(seller, factory):
    """Ha 40 dias: vendas 1 (dinheiro, com desconto) e 2 (credito). Hoje: 3, uma divida recebida e a 1 anulada."""
    _done(_call(seller, "abrir", {"amount": 5000}))
    _done(_sell(seller, (1, 2, 789, 1000), tendered=2000))
    _done(_credit(seller, (2, 1, 2000), paid=((CASH, 500, 500),)))
    for number in (1, 2):
        _move(factory, number, 40)
    _done(_sell(seller, (2, 1, 2000), method=CARD))
    _done(_receive(seller, 2, 1500, 600, method=MBWAY))
    _enter(seller, ADMIN)  # quem vende nao anula
    _done(_void(seller, 1))
    return seller


def _periods():
    today = service.today()
    old = today - timedelta(days=40)
    return service.Period(old, old), service.Period(today, today), service.Period(old, today)


# ###################################################################################
# (1) VENDAS
# ###################################################################################
def test_a_anulacao_conta_no_dia_em_que_foi_feita(month, factory):
    before, now, both = _periods()
    with factory() as session:
        report = service.sales_report(session, IGREJA, before)
        assert report.rows == [(before.first, 2, 0, 3, D("1.58"), D("34.20"))]
        assert _summary(report) == {
            "Total vendido": D("34.20"), "Vendas": 2, "Vendas anuladas": 0, "Livros": 3, "Descontos": D("1.58"),
            "Vendido a crédito": 15, "Recebido em Dinheiro": D("19.20"),
        }
        report = service.sales_report(session, IGREJA, now)
        assert report.rows == [(now.first, 1, 1, -1, D("-1.58"), D("5.80"))]
        assert _summary(report) == {
            "Total vendido": D("5.80"), "Vendas": 1, "Vendas anuladas": 1, "Livros": -1, "Descontos": D("-1.58"),
            "Dívidas recebidas": 6, "Recebido em Cartão": 20, "Recebido em Dinheiro": D("-14.20"), "Recebido em MB WAY": 6,
        }
        report = service.sales_report(session, IGREJA, both)
        assert [row[0] for row in report.rows] == [now.first, before.first]
        assert _summary(report)["Total vendido"] == 40


def test_o_que_se_recebeu_explica_o_que_se_vendeu(month, factory):
    # Anular uma venda a credito ja paga em parte acaba com o resto da divida.
    _done(_void(month, 2, returned=True))
    with factory() as session:
        for period in _periods():
            values = _summary(service.sales_report(session, IGREJA, period))
            received = sum(value for label, value in values.items() if label.startswith("Recebido em"))
            credit, debts = values.get("Vendido a crédito", 0), values.get("Dívidas recebidas", 0)
            assert received == values["Total vendido"] - credit + debts, period
        rows = cash_service.list_cash(session, IGREJA)
        [totals] = cash_service.cash_totals(session, IGREJA, rows).values()
        values = _summary(service.sales_report(session, IGREJA, _periods()[2]))
        assert (values["Total vendido"], values["Livros"]) == (totals.sales_total, totals.books) == (20, 1)


def test_o_dia_acaba_as_cinco_de_lisboa(month, factory):
    with factory() as session:
        sale = session.scalars(select(BookstoreSale).where(BookstoreSale.number == 3)).one()
        # No verao Lisboa esta uma hora a frente: 03:59 UTC ainda e o dia anterior, 04:00 ja nao.
        for moment, day in (((2026, 7, 5, 3, 59), date(2026, 7, 4)), ((2026, 7, 5, 4, 0), date(2026, 7, 5)),
                            ((2026, 1, 5, 4, 59), date(2026, 1, 4)), ((2026, 1, 5, 5, 0), date(2026, 1, 5))):
            sale.sold_at = datetime(*moment, tzinfo=timezone.utc)
            session.commit()
            for shift, count in ((-1, 0), (0, 1), (1, 0)):
                period = service.Period(day + timedelta(days=shift), day + timedelta(days=shift))
                assert _summary(service.sales_report(session, IGREJA, period))["Vendas"] == count, (moment, shift)


@pytest.mark.parametrize("first,last,message", [
    ("ontem", "", "datas válidas"), ("2026-02-30", "", "datas válidas"), ("0001-01-01", "2026-01-01", "datas válidas"),
    ("2026-01-02", "9999-12-31", "datas válidas"), ("2026-02-02", "2026-02-01", "não pode ser depois"),
])
def test_periodo_invalido(month, first, last, message):
    with pytest.raises(CatalogError, match=message):
        service.parse_period(first, last)
    _enter(month, ADMIN)
    page = month.get(URL, params={"de": first, "ate": last})
    assert page.status_code == 422 and message in page.text
    assert month.get(f"{URL}/excel", params={"de": first, "ate": last}).status_code == 422


def test_sem_datas_e_o_mes_atual():
    today = service.today()
    assert service.parse_period("", "") == service.Period(today.replace(day=1), today)


# ###################################################################################
# (2) LIVROS E MARGEM
# ###################################################################################
def test_margem_igual_aos_movimentos(month, factory):
    with factory() as session:
        author = BookstoreList(entity_id=IGREJA, kind="author", name="Autora")
        session.add(author)
        session.flush()
        session.scalars(select(BookstoreProduct).where(BookstoreProduct.title == "Livro A")).one().author_id = author.id
        session.commit()
        before, now, both = _periods()
        report = service.books_report(session, IGREJA, before)
        assert report.rows == [
            ("Livro B", 1, D(20), D(12), D(8), D("40.0")), ("Livro A", 2, D("14.20"), D(8), D("6.20"), D("43.7"))]
        assert _summary(report) == {
            "Vendas": D("34.20"), "Custo": 20, "Margem": D("14.20"), "Margem %": D("41.5"), "Livros": 3}
        # A anulacao devolve a venda e o custo no dia dela.
        assert service.books_report(session, IGREJA, now).rows[1] == ("Livro A", -2, D("-14.20"), -8, D("-6.20"), None)
        report = service.books_report(session, IGREJA, both)
        assert report.rows[1] == ("Livro A", 0, 0, 0, 0, None)
        moves = session.execute(select(BookstoreStockMovement.quantity, BookstoreStockMovement.unit_cost).where(
            BookstoreStockMovement.kind.in_(("sale", "void")))).all()
        values = _summary(report)
        assert (values["Livros"], values["Custo"]) == (
            -sum(row.quantity for row in moves), -sum(row.quantity * row.unit_cost for row in moves)) == (2, 24)
        for group in service.GROUPS:
            assert _summary(service.books_report(session, IGREJA, before, group)) == _summary(
                service.books_report(session, IGREJA, before)), group
        assert [row[0] for row in service.books_report(session, IGREJA, before, "autor").rows] == ["Sem autor", "Autora"]


def test_livro_sem_custo_avisa(month, factory):
    with factory() as session:
        assert len(service.books_report(session, IGREJA, _periods()[2]).notes) == 1
        sale = select(BookstoreSale.id).where(BookstoreSale.number == 3).scalar_subquery()
        session.scalars(select(BookstoreSaleLine).where(BookstoreSaleLine.sale_id == sale)).one().unit_cost = 0
        session.commit()
        assert "1 livro vendido sem custo conhecido" in service.books_report(session, IGREJA, _periods()[2]).notes[1]


# ###################################################################################
# (3) STOCK E DIVIDAS
# ###################################################################################
def test_stock_ao_custo_minimos_e_parados(month, factory):
    with factory() as session:
        report = service.stock_report(session, IGREJA)
        assert [(row[0], row[1], row[4]) for row in report.rows] == [("Livro A", 10, 40), ("Livro B", 1, 12)]
        assert _summary(report) == {"Valor ao custo": 52, "Exemplares": 11, "Títulos": 2}
        # A venda do Livro A foi anulada: nao conta como venda.
        assert [row[6] for row in report.rows] == [None, service.today()]
        book = session.scalars(select(BookstoreProduct).where(BookstoreProduct.title == "Livro B")).one()
        assert service.stock_report(session, IGREJA, "minimo").rows == []
        book.min_stock = 1
        session.commit()
        # O livro inativo sem stock nao pede reposicao.
        assert [row[0] for row in service.stock_report(session, IGREJA, "minimo").rows] == ["Livro B"]
        assert service.stock_report(session, IGREJA, "parados90").rows == []
        for row in session.scalars(select(BookstoreProduct).where(BookstoreProduct.entity_id == IGREJA)):
            row.created_at = datetime.now(timezone.utc) - timedelta(days=100)
        session.commit()
        assert [row[0] for row in service.stock_report(session, IGREJA, "parados90").rows] == ["Livro A"]
        assert service.stock_report(session, IGREJA, "parados180").rows == []


def test_meio_centimo_igual_em_todos_os_ecras(month, factory):
    with factory() as session:
        for row in session.scalars(select(BookstoreProduct).where(BookstoreProduct.stock_quantity > 0)):
            row.average_cost = D("3.945") if row.title == "Livro B" else D("0.3045")
        session.commit()
        # 1 x 3,945 e 10 x 0,3045: a soma e a dos valores que se veem.
        assert _summary(service.stock_report(session, IGREJA))["Valor ao custo"] == D("7.00")
    _enter(month, ADMIN)
    for path, params in ((URL, {"tab": "stock"}), ("/livraria/compras", {"tab": "inventario"})):
        page = month.get(path, params=params).text
        assert "3,95 €" in page and "3,05 €" in page and "7,00 €" in page, path
    assert "3,95 €" in month.get("/livraria/catalogo").text


def test_dividas_por_pessoa_sem_telefone(month, factory):
    _done(_credit(month, (1, 1, 789)))
    _done(_credit(month, (1, 1, 789), customer={"name": "=1+1", "phone": "912345678"}))
    with factory() as session:
        report = service.debts_report(session, IGREJA)
        assert report.rows == [
            ("=1+1", "VS00000005", service.today(), D("7.89")),
            ("Ana Conceição", "VS00000002, VS00000004", _periods()[0].first, D("16.89")),
        ]
        assert _summary(report) == {"Total por receber": D("24.78"), "Clientes": 2}
    _enter(month, ADMIN)
    page = month.get(URL, params={"tab": "dividas"}).text
    assert "Ana Conceição" in page and "16,89 €" in page and "912345678" not in page
    file = month.get(f"{URL}/excel", params={"tab": "dividas"})
    book = load_workbook(BytesIO(file.content))
    cells = [str(cell.value) for sheet in book for row in sheet.iter_rows() for cell in row]
    assert "Ana Conceição" in cells and not [text for text in cells if "912345678" in text or "910 000" in text]
    cell = book["Dívidas"]["A2"]
    # Texto, nunca uma formula.
    assert (cell.value, cell.data_type) == ("=1+1", "s")


# ###################################################################################
# (4) ECRA, EXCEL E ACESSO
# ###################################################################################
def test_ecra_e_excel_mostram_o_mesmo(month):
    before, _, both = _periods()
    _enter(month, ADMIN)
    params = {"de": both.first.isoformat(), "ate": both.last.isoformat()}
    page = month.get(URL, params=params)
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    for text in ("40,00 €", "34,20 €", f"{before.first:%d/%m/%Y}", "Recebido em Dinheiro", "Transferir Excel"):
        assert text in page.text, text
    assert "tab=livros&amp;de=" in page.text
    page = month.get(URL, params={**params, "tab": "livros", "ver": "categoria"}).text
    assert "Sem categoria" in page and "40,0 %" in page
    file = month.get(f"{URL}/excel", params={**params, "tab": "livros"})
    assert file.status_code == 200 and f"livraria-livros-{params['de']}-a-{params['ate']}.xlsx" in file.headers["content-disposition"]
    book = load_workbook(BytesIO(file.content))
    assert [[cell.value for cell in row] for row in book["Livros"].iter_rows(max_row=2)] == [
        ["Livro", "Quantidade", "Vendas", "Custo", "Margem", "Margem %"], ["Livro B", 2, 40, 24, 16, 0.4]]
    summary = {row[0].value: row[1].value for row in book["Resumo"].iter_rows()}
    assert summary["Entidade"] == "Igreja" and summary["Margem"] == 16 and summary["Agrupar por"] == "Livro"
    for tab in ("vendas", "stock", "dividas"):
        assert month.get(f"{URL}/excel", params={"tab": tab}).status_code == 200, tab
        assert month.get(URL, params={"tab": tab, "ver": "qualquer"}).status_code == 200, tab
    assert month.get(URL, params={"tab": "outro"}).status_code == 404


def test_sem_acesso_nem_dados_de_outra_entidade(month, factory):
    for path in (URL, f"{URL}/excel"):
        for user, entity in ((VENDEDOR, IGREJA), (SEM_PERFIL, IGREJA), (DE_OUTRA, OUTRA)):
            _enter(month, user, entity)
            assert month.get(path).status_code == 403, (path, user)
    with factory() as session:
        for report in (
            service.sales_report(session, OUTRA, _periods()[2]), service.books_report(session, OUTRA, _periods()[2]),
            service.stock_report(session, OUTRA), service.debts_report(session, OUTRA),
        ):
            assert report.rows == []
