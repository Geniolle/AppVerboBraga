"""Livraria, etapa 4: a simulacao lista o que entra e o que precisa de correcao. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from html import unescape
from io import BytesIO

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from appgenesis.config.settings import settings
from appgenesis.models import (
    BookstoreList, BookstoreProduct, BookstorePurchase, BookstorePurchaseLine, BookstoreStockMovement,
)
from appgenesis.modules.bookstore import covers, workbook
from appgenesis.modules.bookstore.importing import cover_key
from appgenesis.modules.bookstore.purchases import today
from appgenesis.modules.bookstore.stock import stock_differences
from appgenesis.modules.bookstore.workbook import parse_day, parse_money, parse_percent

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, SEM_PERFIL, client, factory,
)
from test_livraria_catalogo_v1 import _image

URL = "/livraria/catalogo/importar"
ORIGIN = {"Origin": "http://testserver"}
ISBN_A, ISBN_B, ISBN_C = "9780306406157", "9788573435030", "9781861972712"
EAN_A, EAN_B = "7890000000017", "7890000000024"

TITLES_HEAD = ["ID_TABLE", "ARTIGO", "EDITORA", "AUTOR", "TITULOS", "ISBN", "CAPA DO LIVRO"]
PURCHASES_HEAD = [
    "ID_TABLE", "DATA DA COMPRA", "ARTIGO", "TITULOS", "EDITORA", "AUTOR", "ISBN", "VALOR CAPA", "DESCONTO", "QUANTIDADE",
    "VALOR UNITÁRIO", "STATUS",
]
SALES_HEAD = [
    "Nº DOCNUN", "DATA DA VENDA", "TÍTULO 1", "PREÇO DE CAPA 1", "QUANTIDADE 1", "ISBN1", "TÍTULO 2", "PREÇO DE CAPA 2",
    "ISBN2", "FORMA DE PAGAMENTO", "TOTAL A PAGAR", "NOME DO CLIENTE", "PAGAMENTO VALIDADO", "ID_INTERNO",
]


@pytest.fixture(autouse=True)
def _covers_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(covers, "settings", replace(settings, BOOKSTORE_COVERS_DIR=tmp_path))
    return tmp_path


@pytest.fixture()
def admin(client):
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    return client


def _title(title, isbn="", author="Autor A", publisher="Editora X", cover="", kind="LIVRO"):
    return ["1", kind, publisher, author, title, isbn, cover]


def _purchase(key, title, isbn="", *, day="20/09/2025", price="10,00€", discount="40%", quantity="2", unit="",
              publisher="Editora X", status="CONCLUÍDO"):
    return [key, day, "LIVRO", title, publisher, "Autor A", isbn, price, discount, quantity, unit, status]


def _sale(document, title, price, isbn="", *, payment="TPA", second=("", "", ""), validated=None, day="21/09/2025"):
    return [document, day, title, price, 1, isbn, *second, payment, price, "Pessoa Secreta", validated, document]


def _sheet(titles=(), purchases=(), sales=(), drop=None):
    book = Workbook()
    book.remove(book.active)
    for name, head, rows in (
        ("TITULOS", TITLES_HEAD, titles), ("DB_COMPRAS", PURCHASES_HEAD, purchases), ("DB_VENDAS", SALES_HEAD, sales),
        ("EmailLideres", ["EMAIL"], [["contacto@secreto.invalid"]]),
    ):
        if name == drop:
            continue
        page = book.create_sheet(name)
        for row in (head, *rows):
            page.append(list(row))
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _send(client, content, confirm=""):
    return client.post(
        URL, data={"confirmar": confirm} if confirm else {}, files={"folha": ("folha.xlsx", content)}, headers=ORIGIN)


def _import(client, content):
    """Simula, confirma o que viu e devolve o relatorio final."""
    simulated = _send(client, content)
    assert simulated.status_code == 200, simulated.text[:2000]
    mark = re.search(r'data-import-confirm="([0-9a-f]{64})"', simulated.text)
    assert mark, simulated.text[:2000]
    done = _send(client, content, mark.group(1))
    assert "Importação concluída" in done.text, done.text[:2000]
    return done.text


def _notes(html, card="bloqueados"):
    """(separador, linha, titulo, mensagem) de cada problema."""
    table = re.search(rf'id="importar-{card}-table".*?</table>', html, re.S)
    if not table:
        return []
    cells = [
        [unescape(cell).strip() for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        for row in re.findall(r"<tr>(.*?)</tr>", table.group(0).split("<tbody>")[1], re.S)
    ]
    return [(*place.split(", linha "), *rest) for place, *rest in cells]


def _books(factory):
    with factory() as session:
        return {row.title: row for row in session.scalars(select(BookstoreProduct).order_by(BookstoreProduct.id))}


def _count(factory, model):
    with factory() as session:
        return session.scalar(select(func.count()).select_from(model))


# ###################################################################################
# (1) PRONTO QUANDO: O RELATORIO LISTA O QUE ENTRA E O QUE PRECISA DE CORRECAO
# ###################################################################################
def test_simular_nao_grava_e_importar_grava_o_que_o_relatorio_mostrou(admin, factory):
    content = _sheet(
        titles=[
            _title("Livro A", "0-306-40615-2", cover="TITULOS_Images/LIVRO A_ VOL. 1.png"),
            _title("Livro B", "978658052915"),
            _title("Livro C", author="Autor B", publisher="Editora Y"),
        ],
        purchases=[
            _purchase("1", "LIVRO A", ISBN_A),
            _purchase("2", "Livro B", "978658052915", quantity="3"),
            _purchase("3", "Livro A", ISBN_A, quantity="", day="01/10/2025"),
        ],
    )
    page = _send(admin, content)
    assert page.status_code == 200 and "Simulação" in page.text
    assert _notes(page.text) == [
        ("DB_COMPRAS", "4", "Livro A", "A quantidade tem de ser um número inteiro, de 1 a 99999.")]
    assert [note[:3] for note in _notes(page.text, "avisos")] == [("TITULOS", "3", "Livro B"), ("TITULOS", "4", "Livro C")]
    for model in (BookstoreProduct, BookstoreList, BookstorePurchase, BookstoreStockMovement):
        assert _count(factory, model) == 0

    final = _import(admin, content)
    assert _notes(final) == _notes(page.text)
    books = _books(factory)
    book = books["Livro A"]
    assert (book.isbn, book.price, book.stock_quantity, book.average_cost) == (ISBN_A, Decimal("10"), 2, Decimal("6"))
    assert (books["Livro B"].isbn, books["Livro B"].stock_quantity) == (None, 3)
    assert (books["Livro C"].is_active, books["Livro C"].price) == (False, Decimal("0"))
    with factory() as session:
        # A mesma data e a mesma editora sao uma so compra.
        purchase = session.scalars(select(BookstorePurchase)).one()
        assert (purchase.supplier_name, purchase.purchased_on) == ("Editora X", date(2025, 9, 20))
        assert {(row.kind, row.name) for row in session.scalars(select(BookstoreList))} == {
            ("category", "LIVRO"), ("author", "Autor A"), ("author", "Autor B"), ("publisher", "Editora X"),
            ("publisher", "Editora Y"),
        }
        assert stock_differences(session, IGREJA) == []


def test_importar_outra_vez_so_traz_o_que_foi_corrigido(admin, factory):
    titles = [_title("Livro A", ISBN_A)]
    first = _sheet(titles, [_purchase("1", "Livro A", ISBN_A), _purchase("2", "Livro A", ISBN_A, quantity="x")])
    _import(admin, first)
    page = _send(admin, first)
    assert "Não há nada novo para gravar." in page.text and "data-import-confirm" not in page.text

    _import(admin, _sheet(titles, [_purchase("1", "Livro A", ISBN_A), _purchase("2", "Livro A", ISBN_A, quantity="5")]))
    assert _books(factory)["Livro A"].stock_quantity == 7
    with factory() as session:
        assert session.scalars(select(BookstorePurchaseLine.import_key).order_by(BookstorePurchaseLine.id)).all() == ["1", "2"]


def test_um_livro_que_ja_existe_nunca_muda(admin, factory):
    with factory() as session:
        session.add_all([
            BookstoreProduct(entity_id=IGREJA, number=1, title="Nome da loja", isbn=ISBN_A, price=99),
            BookstoreProduct(entity_id=IGREJA, number=2, title="Livro B", price=5),
            BookstoreProduct(entity_id=IGREJA, number=3, title="Livro parado", price=5, is_active=False),
        ])
        session.commit()
    final = _import(admin, _sheet(
        [_title("Livro A", ISBN_A), _title("LIVRO  B", ISBN_B), _title("Livro parado")],
        [_purchase("1", "Livro A", ISBN_A), _purchase("2", "Livro parado")],
    ))
    books = _books(factory)
    assert set(books) == {"Nome da loja", "Livro B", "Livro parado"}
    assert (books["Nome da loja"].price, books["Nome da loja"].stock_quantity) == (Decimal("99"), 2)
    assert books["Nome da loja"].author_id is None and books["Livro B"].isbn is None
    assert f"Acrescente lá o ISBN {ISBN_B}." in _notes(final, "avisos")[0][3]
    assert "está inativo no Catálogo" in _notes(final)[0][3]


def test_se_algo_mudou_depois_da_simulacao_nao_grava(admin, factory):
    content = _sheet([_title("Livro A", ISBN_A)], [_purchase("1", "Livro A", ISBN_A)])
    mark = re.search(r'data-import-confirm="(\w+)"', _send(admin, content).text).group(1)
    other = _sheet([_title("Livro A", ISBN_A)], [_purchase("1", "Livro A", ISBN_A, quantity="20")])
    page = _send(admin, other, mark)
    assert "mudaram desde a simulação" in page.text and _count(factory, BookstoreProduct) == 0
    with factory() as session:
        session.add(BookstoreProduct(entity_id=IGREJA, number=1, title="Livro A", isbn=ISBN_A, price=1))
        session.commit()
    assert "mudaram desde a simulação" in _send(admin, content, mark).text
    assert _count(factory, BookstorePurchase) == 0


# ###################################################################################
# (2) PROBLEMAS DA FOLHA
# ###################################################################################
def test_dois_titulos_com_o_mesmo_isbn_nao_entram_nem_as_compras_deles(admin, factory):
    page = _send(admin, _sheet(
        [_title("Livro A", ISBN_A), _title("Outro livro", ISBN_A), _title("Livro B", ISBN_B)],
        [_purchase("1", "Livro A", ISBN_A), _purchase("2", "Outro livro"), _purchase("3", "Livro B", ISBN_B)],
    ))
    notes = _notes(page.text)
    assert [note[:3] for note in notes] == [
        ("TITULOS", "2", "Livro A"), ("TITULOS", "3", "Outro livro"), ("DB_COMPRAS", "2", "Livro A"),
        ("DB_COMPRAS", "3", "Outro livro"),
    ]
    assert "linha 3" in notes[0][3] and "linha 2" in notes[1][3]


def test_titulos_repetidos_e_edicoes_diferentes(admin, factory):
    final = _import(admin, _sheet(
        [
            _title("Livro A", ISBN_A), _title("LIVRO A.", ISBN_A), _title("Livro A"),
            _title("Bíblia", ISBN_B, author="JOÃO"), _title("Bíblia", ISBN_C, author="JOAO"),
        ],
        [_purchase("1", "Bíblia", ISBN_C), _purchase("2", "Bíblia"), _purchase("3", "Livro A", ISBN_B)],
    ))
    with factory() as session:
        assert sorted(session.scalars(select(BookstoreProduct.isbn))) == sorted([ISBN_A, ISBN_B, ISBN_C])
        assert session.scalars(select(BookstoreList.name).where(BookstoreList.kind == "author")).all() == ["Autor A", "JOÃO"]
    notes = _notes(final, "avisos")
    assert [note[:2] for note in notes] == [
        ("TITULOS", "2"), ("TITULOS", "3"), ("TITULOS", "4"), ("TITULOS", "6"), ("DB_COMPRAS", "4")]
    assert "«Bíblia»" in notes[-1][3]
    # Sem codigo nao se sabe qual das edicoes; com o codigo de outro livro vale o codigo.
    assert [note[1:] for note in _notes(final)] == [
        ("3", "Bíblia", "Há mais de um livro com este título. Confirme o código.")]


def test_codigo_de_barras_que_nao_e_isbn_fica_no_codigo_de_barras(admin, factory):
    content = _sheet(
        [_title("Bíblia azul", EAN_A), _title("Bíblia verde", "7890000000025"), _title("Livro A", ISBN_A)],
        [_purchase("1", "", EAN_A)],
    )
    final = _import(admin, content)
    books = _books(factory)
    blue, green = books["Bíblia azul"], books["Bíblia verde"]
    assert (blue.isbn, blue.barcode, blue.stock_quantity, blue.is_active) == (None, EAN_A, 2, True)
    assert (green.isbn, green.barcode) == (None, None)
    assert (books["Livro A"].isbn, books["Livro A"].barcode) == (ISBN_A, None)
    assert EAN_A in final and _notes(final) == []
    # So o digito de controlo errado da aviso de codigo.
    assert [note[2] for note in _notes(final, "avisos") if "inválido" in note[3]] == ["Bíblia verde"]
    # Importar outra vez reconhece-a pelo codigo de barras.
    _import(admin, _sheet([_title("Outro nome", EAN_A)], [_purchase("2", "Outro nome", EAN_A)]))
    assert _count(factory, BookstoreProduct) == 3 and _books(factory)["Bíblia azul"].stock_quantity == 4


def test_codigo_de_barras_repetido_ou_que_falta_no_catalogo(admin, factory):
    with factory() as session:
        session.add_all([
            BookstoreProduct(entity_id=IGREJA, number=1, title="Bíblia azul", isbn=ISBN_A, price=5),
            BookstoreProduct(entity_id=IGREJA, number=2, title="Bíblia verde", barcode=EAN_B, price=5),
        ])
        session.commit()
    page = _send(admin, _sheet([
        _title("Bíblia azul", EAN_A), _title("Bíblia rosa", "7890000000031"), _title("Bíblia preta", "7890000000031")])).text
    assert [note[2] for note in _notes(page)] == ["Bíblia rosa", "Bíblia preta"]
    assert _notes(page)[0][3].startswith("O código de barras 7890000000031 também está na linha 4,")
    assert f"Acrescente lá o código de barras {EAN_A}." in _notes(page, "avisos")[0][3]


@pytest.mark.parametrize(("change", "message"), [
    ({"status": "PENDENTE"}, "não está concluída (STATUS: PENDENTE)"),
    ({"status": ""}, "não está concluída (STATUS: vazio)"),
    ({"day": "31/02/2025"}, "Data da compra inválida: 31/02/2025."),
    ({"day": (today() + timedelta(days=1)).strftime("%d/%m/%Y")}, "Data da compra inválida"),
    ({"price": "abc"}, "Valor de capa inválido: abc."),
    ({"price": ""}, "Valor de capa inválido: vazio."),
    ({"quantity": "1.5"}, "A quantidade tem de ser"),
    ({"discount": "150%"}, "percentagem de 0 a 100"),
])
def test_uma_linha_de_compra_errada_fica_de_fora(admin, change, message):
    page = _send(admin, _sheet([_title("Livro A", ISBN_A)], [_purchase("1", "Livro A", ISBN_A, **change)]))
    notes = _notes(page.text)
    assert len(notes) == 1 and message in notes[0][3], notes


def test_linhas_com_o_mesmo_id_ou_sem_id_ficam_de_fora(admin):
    page = _send(admin, _sheet([_title("Livro A", ISBN_A)], [
        _purchase("1", "Livro A"), _purchase("1", "Livro A"), _purchase("", "Livro A"), _purchase("4", "", quantity="1")]))
    assert [note[1] for note in _notes(page.text)] == ["2", "3", "4", "5"]


def test_avisa_quando_o_valor_unitario_nao_bate(admin, factory):
    final = _import(admin, _sheet([_title("Livro A", ISBN_A)], [_purchase("1", "Livro A", ISBN_A, unit="7,50€")]))
    assert "O valor unitário é 7,50 €, mas a capa menos o desconto dá 6,00 €." in _notes(final, "avisos")[0][3]
    assert _books(factory)["Livro A"].average_cost == Decimal("6")


# ###################################################################################
# (3) PRECOS E VENDAS A CREDITO
# ###################################################################################
def test_preco_da_compra_mais_recente_e_so_depois_da_venda(admin, factory):
    final = _import(admin, _sheet(
        [_title("Livro A", ISBN_A), _title("Livro B", ISBN_B), _title("Livro C")],
        [
            _purchase("1", "Livro A", ISBN_A, price="12,00€", day="01/12/2025"),
            _purchase("2", "Livro A", ISBN_A, price="9,00€", day="01/10/2025"),
        ],
        [
            _sale("V1", "Livro A", "20,00", ISBN_A, day="01/01/2026"),
            _sale("V2", "Livro B", "3,00", ISBN_B, second=("Livro C", "7,89", "")),
            _sale("V3", "Livro B", "4,00", ISBN_B, day="05/10/2025", payment="CRÉDITO", validated=True),
        ],
    ))
    assert {title: book.price for title, book in _books(factory).items()} == {
        "Livro A": Decimal("12"), "Livro B": Decimal("4"), "Livro C": Decimal("7.89")}
    assert _notes(final, "creditos") == [("V3", "4", "05/10/2025", "4,00", "Sim")]


def test_uma_compra_por_corrigir_nao_decide_o_preco(admin, factory):
    future = (today() + timedelta(days=400)).strftime("%d/%m/%Y")
    _import(admin, _sheet(
        [_title("Livro A", ISBN_A), _title("Livro B", ISBN_B), _title("Livro C")],
        [
            _purchase("1", "Livro A", ISBN_A, price="8,00€"),
            _purchase("2", "Livro A", ISBN_A, price="80,00€", day=future),
            _purchase("3", "Livro A", ISBN_A, price="70,00€", day="01/12/2025", status="PENDENTE"),
            _purchase("4", "Livro B", ISBN_B, price="60,00€", status="PENDENTE"),
            _purchase("5", "Livro C", price="6,00€", status="PENDENTE"),
        ],
        [_sale("V1", "Livro B", "5,00", ISBN_B), _sale("V2", "Livro B", "50,00", ISBN_B, day=future)],
    ))
    assert {title: (book.price, book.is_active) for title, book in _books(factory).items()} == {
        "Livro A": (Decimal("8"), True), "Livro B": (Decimal("5"), True), "Livro C": (Decimal("6"), True)}


def test_avisa_se_uma_linha_ja_importada_mudou_na_folha(admin, factory):
    titles = [_title("Livro A", ISBN_A), _title("Livro B", ISBN_B)]
    _import(admin, _sheet(titles, [_purchase("1", "Livro A", ISBN_A), _purchase("2", "Livro B", ISBN_B)]))
    page = _send(admin, _sheet(titles, [
        _purchase("1", "Livro A", ISBN_A, quantity="9"), _purchase("2", "Livro A", ISBN_A)]))
    notes = _notes(page.text, "avisos")
    assert [note[1] for note in notes] == ["2", "3"] and all("já entrou na compra 1" in note[3] for note in notes)
    assert {title: book.stock_quantity for title, book in _books(factory).items()} == {"Livro A": 2, "Livro B": 2}


def test_o_que_a_gravacao_recusa_fica_na_linha_e_nao_para_tudo(admin, factory):
    final = _import(admin, _sheet([_title("Livro A", ISBN_A)], [
        _purchase("1", "Livro A", ISBN_A), _purchase("2", "Livro A", ISBN_A, publisher="E" * 200),
        _purchase("3", "Livro A", ISBN_A, price="1234567890", day="01/01/2025")]))
    assert [note[1] for note in _notes(final)] == ["3", "4"] and _books(factory)["Livro A"].stock_quantity == 2


def test_nenhum_contacto_aparece_no_relatorio(admin):
    page = _send(admin, _sheet([_title("Livro A")], [], [_sale("V1", "Livro A", "3,00", payment="CREDITO")])).text
    assert "Pessoa Secreta" not in page and "secreto.invalid" not in page and "V1" in page


# ###################################################################################
# (4) FICHEIRO
# ###################################################################################
def test_celulas_com_numeros_datas_e_percentagens(admin, factory):
    book = Workbook()
    book.remove(book.active)
    pages = {name: book.create_sheet(name) for name in ("titulos", "DB_COMPRAS", "DB_VENDAS")}
    pages["titulos"].append(TITLES_HEAD)
    pages["titulos"].append([1, "LIVRO", "Editora X", "#N/A", "Livro A", int(ISBN_A), None])
    pages["DB_COMPRAS"].append(PURCHASES_HEAD)
    pages["DB_COMPRAS"].append([
        7, datetime(2025, 9, 20, 10, 30), "LIVRO", "Livro A", "Editora X", None, int(ISBN_A), 4.92, 0.5, 3, 2.46, "Concluído"])
    pages["DB_COMPRAS"].cell(2, 9).number_format = "0%"
    pages["DB_VENDAS"].append(SALES_HEAD)
    buffer = BytesIO()
    book.save(buffer)
    final = _import(admin, buffer.getvalue())
    assert _notes(final) == [] and _notes(final, "avisos") == []
    row = _books(factory)["Livro A"]
    assert (row.isbn, row.price, row.stock_quantity, row.average_cost) == (ISBN_A, Decimal("4.92"), 3, Decimal("2.46"))
    assert row.author_id is None


def test_valores_em_texto():
    assert [parse_money(value) for value in ("4,92€", "4.92", "1 618,12 €", "1.618,12", "0", "", "-3")] == [
        Decimal("4.92"), Decimal("4.92"), Decimal("1618.12"), Decimal("1618.12"), None, None, None]
    assert [parse_percent(value) for value in ("50%", "50", "0,5", "0.075", "12,5 %", "")] == [
        "50", "50", "50", "7,5", "12,5", ""]
    assert parse_day("23/09/2025 08:28:15") == parse_day("2025-09-23") == date(2025, 9, 23)
    assert cover_key("TITULOS_Images/PRINCÍPE EM_ O REINO - VOL. 1.png") == "principe em o reino vol 1"


@pytest.mark.parametrize(("content", "message"), [
    (b"nao e uma folha", "não é uma folha .xlsx válida"),
    (_sheet(drop="DB_COMPRAS"), "Faltam separadores na folha: DB_COMPRAS."),
])
def test_recusa_outro_ficheiro(admin, content, message):
    page = _send(admin, content)
    assert page.status_code == 422 and message in page.text


def test_recusa_ficheiro_grande_e_colunas_em_falta(admin, monkeypatch):
    book = Workbook()
    book.active.title = "TITULOS"
    book.active.append(["TITULOS"])
    book.create_sheet("DB_COMPRAS")
    book.create_sheet("DB_VENDAS")
    buffer = BytesIO()
    book.save(buffer)
    page = _send(admin, buffer.getvalue())
    assert page.status_code == 422 and "Faltam colunas no separador TITULOS: ISBN" in page.text
    monkeypatch.setattr(workbook, "MAX_UNPACKED_MB", 0)
    assert "demasiado grande" in _send(admin, _sheet()).text


# ###################################################################################
# (5) CAPAS
# ###################################################################################
def _cover_map(html):
    found = re.search(r'data-import-covers="([^"]*)"', html)
    return json.loads(unescape(found.group(1))) if found else {}


def test_cada_capa_vai_para_o_seu_livro_e_nunca_substitui(admin, factory, _covers_dir):
    content = _sheet([_title("Livro A", ISBN_A, cover="TITULOS_Images/LIVRO A_ VOL. 1.png")], [_purchase("1", "Livro A", ISBN_A)])
    # Na simulacao o livro ainda nao existe: nao ha capa para enviar.
    assert _cover_map(_send(admin, content).text) == {}
    assert _cover_map(_import(admin, content)) == {"livro a vol 1": [1]}
    # Mais tarde, a mesma folha volta a dizer que capas faltam.
    assert _cover_map(_send(admin, content).text) == {"livro a vol 1": [1]}

    def send(book, image):
        return admin.post(
            f"{URL}/capa", data={"livro": book}, files={"capa": ("a.png", image, "image/png")}, headers=ORIGIN)

    assert send("1", b"nada").status_code == 422 and send("99", _image()).status_code == 422
    assert list(_covers_dir.iterdir()) == []
    assert send("1", _image()).json() == {"saved": True}
    path = _books(factory)["Livro A"].cover_path
    assert send("1", _image((300, 300))).json() == {"saved": False}
    assert _books(factory)["Livro A"].cover_path == path and len(list(_covers_dir.iterdir())) == 1
    assert _cover_map(_send(admin, content).text) == {}


# ###################################################################################
# (6) ACESSO E ISOLAMENTO
# ###################################################################################
def test_so_entra_quem_cria_nos_dois_menus(admin, client, monkeypatch):
    assert "Importar" in admin.get("/livraria/catalogo").text and admin.get(URL).status_code == 200
    from appgenesis.routes.bookstore import access

    original = access.resolve_menu_actions_v1
    with monkeypatch.context() as patch:
        patch.setattr(
            access, "resolve_menu_actions_v1",
            lambda *args, **kwargs: frozenset() if kwargs["menu_key"] == "livraria_compras" else original(*args, **kwargs))
        assert URL not in admin.get("/livraria/catalogo").text
        assert admin.get(URL).status_code == 403 and _send(admin, _sheet()).status_code == 403
    client.get(f"/test-login/{SEM_PERFIL}/{IGREJA}")
    assert client.get(URL).status_code == 403


def test_nao_ve_nem_muda_outra_entidade(admin, factory):
    with factory() as session:
        session.add(BookstoreProduct(entity_id=OUTRA, number=9, title="Livro A", isbn=ISBN_A, price=5))
        session.commit()
    _import(admin, _sheet([_title("Livro A", ISBN_A)], [_purchase("1", "Livro A", ISBN_A)]))
    with factory() as session:
        rows = session.scalars(select(BookstoreProduct).order_by(BookstoreProduct.entity_id, BookstoreProduct.id)).all()
        assert sorted((row.entity_id, row.stock_quantity) for row in rows) == sorted([(OUTRA, 0), (IGREJA, 2)])
