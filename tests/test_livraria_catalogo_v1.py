"""Livraria, etapa 2: um livro com capa e criado, editado e inativado. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

import re
from dataclasses import replace
from decimal import Decimal
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from appgenesis.config.settings import settings
from appgenesis.models import BookstoreList, BookstoreProduct, BookstoreStockMovement
from appgenesis.modules.bookstore import covers
from appgenesis.modules.bookstore.catalog import CatalogError, normalize_isbn, parse_price, proper_name, save_item
from appgenesis.modules.bookstore.purchases import HeaderInput, LineInput, register_purchase, today
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.services import access_filter

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, SEM_PERFIL, VENDEDOR, client, factory,
)

URL = "/livraria/catalogo"
ORIGIN = {"Origin": "http://testserver"}
ISBN = "9780306406157"
BOOK = {"titulo": "Livro de teste", "preco": "12,50", "stock_minimo": "2", "estado": "ativo"}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(covers, "settings", replace(settings, BOOKSTORE_COVERS_DIR=tmp_path))
    return tmp_path


@pytest.fixture()
def admin(client):
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    return client


def _post(client, tab="livros", key="", files=None, **data):
    return client.post(
        URL, params={"tab": tab, "editar": key} if key else {"tab": tab}, data=data, files=files, headers=ORIGIN)


def _saved(response):
    assert response.status_code == 303, response.text[:2000]
    assert "success=" in response.headers["location"], response.headers["location"]


def _refused(response, message):
    assert response.status_code == 422
    alert = re.search(r'role="alert">(.*?)</p>', response.text)
    assert alert and message in alert.group(1), alert


def _products(factory):
    with factory() as session:
        return session.scalars(select(BookstoreProduct).order_by(BookstoreProduct.id)).all()


def _item(factory, kind="author", name="Autor", entity_id=IGREJA, is_active=True):
    with factory() as session:
        row = BookstoreList(entity_id=entity_id, kind=kind, name=name, is_active=is_active)
        session.add(row)
        session.commit()
        return row.id


def _image(size=(1200, 1800), kind="PNG", mode="RGB"):
    buffer = BytesIO()
    Image.new(mode, size, "red" if mode == "RGB" else None).save(buffer, kind)
    return buffer.getvalue()


def _cover(content, name="capa.png"):
    return {"capa": (name, content, "image/png")}


# ###################################################################################
# (1) PRONTO QUANDO: UM LIVRO COM CAPA E CRIADO, EDITADO E INATIVADO
# ###################################################################################
def test_criar_editar_inativar_e_eliminar_um_livro_com_capa(admin, factory, _isolated):
    author = _item(factory)
    _saved(_post(admin, files=_cover(_image()), **BOOK, autor=author, isbn="0-306-40615-2"))
    book = _products(factory)[0]
    assert (book.number, book.price, book.min_stock, book.author_id) == (1, Decimal("12.50"), 2, author)
    assert book.isbn == ISBN and book.barcode is None
    first = _isolated / book.cover_path.removeprefix(covers.COVER_URL_PREFIX)
    with Image.open(first) as image:
        assert (image.format, image.size) == ("WEBP", (600, 900))

    page = admin.get(URL).text
    assert book.cover_path in page and "12,50 €" in page and "Esgotado" in page
    form = admin.get(URL, params={"tab": "livros", "editar": 1}).text
    assert 'data-admin-inline-edit-form="1"' in form and f'value="{ISBN}"' in form

    # Sem escolher ficheiro a capa fica; com outro, a antiga sai do disco.
    _saved(_post(admin, key="1", **{**BOOK, "titulo": "Outro título", "estado": "inativo"}))
    book = _products(factory)[0]
    assert (book.title, book.is_active) == ("Outro título", False) and first.exists()
    assert "Sem livros ativos." in admin.get(URL).text
    _saved(_post(admin, key="1", files=_cover(_image((300, 400))), **{**BOOK, "estado": "inativo"}))
    assert not first.exists() and len(list(_isolated.iterdir())) == 1

    _saved(_post(admin, key="1", operacao="eliminar"))
    assert _products(factory) == [] and list(_isolated.iterdir()) == []


def test_retirar_a_capa(admin, factory, _isolated):
    _saved(_post(admin, files=_cover(_image()), **BOOK))
    _saved(_post(admin, key="1", retirar_capa="1", **BOOK))
    assert _products(factory)[0].cover_path is None and list(_isolated.iterdir()) == []


# ###################################################################################
# (2) PERMISSOES
# ###################################################################################
def _only(monkeypatch, level):
    profiles = [{"key": "p", "status": "ativo", "menu_origin": "livraria_catalogo", "authorization_level": level}]
    functions = [{"key": "f", "status": "ativo", "authorization_profiles": ["p"], "user_ids": [VENDEDOR]}]
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: functions)
    monkeypatch.setattr(
        access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: profiles)


@pytest.mark.parametrize("level,allowed", [
    ("v2:exibir", set()),
    ("v2:exibir,criar", {"criar"}),
    ("v2:exibir,editar", {"editar"}),
    ("v2:exibir,eliminar", {"eliminar"}),
])
def test_cada_acao_so_com_a_sua_permissao(client, factory, monkeypatch, level, allowed):
    with factory() as session:
        session.add(BookstoreProduct(entity_id=IGREJA, number=1, title="A", price=1, is_active=False))
        session.commit()
    _only(monkeypatch, level)
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    page = client.get(URL, params={"tab": "livros", "editar": 1}).text
    assert ('data-admin-subprocess="livraria-criar"' in page) == ("criar" in allowed)
    assert ("<fieldset" in page and " disabled>" in page) == ("editar" not in allowed)
    assert ('value="eliminar"' in page) == ("eliminar" in allowed)
    for action, response in (
        ("criar", lambda: _post(client, **BOOK)),
        ("editar", lambda: _post(client, key="1", **{**BOOK, "estado": "inativo"})),
        ("eliminar", lambda: _post(client, key="1", operacao="eliminar")),
    ):
        result = response()
        if action in allowed:
            _saved(result)
        else:
            assert result.status_code == 403 and "Não tem permissão para esta ação." in result.text


def test_sem_o_menu_ou_sem_login_nao_grava(client, factory):
    assert _post(client, **BOOK).headers["location"].startswith("/login")
    for user_id in (SEM_PERFIL, VENDEDOR):
        client.get(f"/test-login/{user_id}/{IGREJA}")
        response = _post(client, **BOOK)
        assert response.status_code == 403 and "Não tem acesso a este ecrã" in response.text
    assert _products(factory) == []


# ###################################################################################
# (3) DADOS RECUSADOS
# ###################################################################################
@pytest.mark.parametrize("change,message", [
    ({"titulo": "  "}, "título"),
    ({"preco": ""}, "preço"),
    ({"preco": "NaN"}, "preço"),
    ({"preco": "-1"}, "preço"),
    ({"preco": "1,234"}, "preço"),
    ({"stock_minimo": "1,5"}, "stock mínimo"),
    ({"isbn": "9780306406158"}, "ISBN"),
    ({"categoria": "999"}, "listas"),
])
def test_erro_devolve_o_que_a_pessoa_escreveu(admin, factory, change, message):
    response = _post(admin, **{**BOOK, "codigo_barras": "ABC-1", **change})
    _refused(response, message)
    assert 'value="ABC-1"' in response.text and " open>" in response.text
    assert _products(factory) == []


def test_listas_so_da_entidade_do_tipo_certo_e_ativas(admin, factory):
    wrong = [
        _item(factory, name="De outra", entity_id=OUTRA),
        _item(factory, kind="publisher", name="Editora"),
        _item(factory, name="Inativo", is_active=False),
    ]
    for item_id in wrong:
        _refused(_post(admin, **BOOK, autor=item_id), "listas")
    # Quem ja tinha o autor inativo continua com ele.
    with factory() as session:
        session.add(BookstoreProduct(entity_id=IGREJA, number=1, title="A", price=1, author_id=wrong[2]))
        session.commit()
    _saved(_post(admin, key="1", **BOOK, autor=wrong[2]))
    assert _products(factory)[0].author_id == wrong[2]


def test_um_codigo_aponta_para_um_so_livro(admin, factory):
    _saved(_post(admin, **{**BOOK, "estado": "inativo"}, isbn=ISBN, codigo_barras="CD-7"))
    _refused(_post(admin, **BOOK, isbn=ISBN), "(inativo)")
    _refused(_post(admin, **BOOK, codigo_barras=ISBN), "Código de barras já usado")
    _refused(_post(admin, **BOOK, codigo_barras="CD-7"), "Código de barras já usado")
    _saved(_post(admin, key="1", **BOOK, isbn=ISBN, codigo_barras="CD-7"))


def test_stock_e_custo_nao_vem_do_formulario(admin, factory):
    _saved(_post(admin, **BOOK, stock_quantity="99", average_cost="5", stock="99"))
    book = _products(factory)[0]
    assert (book.stock_quantity, book.average_cost) == (0, 0)


def test_livro_de_outra_entidade_nao_se_ve_nem_se_mexe(admin, factory):
    with factory() as session:
        session.add(BookstoreProduct(entity_id=OUTRA, number=5, title="Segredo", price=1, is_active=False))
        session.commit()
    assert "Segredo" not in admin.get(URL, params={"tab": "livros", "editar": 5}).text
    for response in (_post(admin, key="5", **BOOK), _post(admin, key="5", operacao="eliminar")):
        assert response.status_code == 303 and "error=" in response.headers["location"]
    assert _products(factory)[0].title == "Segredo"


def test_so_se_elimina_inativo_e_sem_historico(admin, factory):
    _saved(_post(admin, **BOOK))
    assert "error=" in _post(admin, key="1", operacao="eliminar").headers["location"]
    _saved(_post(admin, key="1", **{**BOOK, "estado": "inativo"}))
    with factory() as session:
        product_id = session.scalars(select(BookstoreProduct.id)).one()
        session.add(BookstoreStockMovement(
            entity_id=IGREJA, product_id=product_id, kind="adjustment", quantity=1, unit_cost=Decimal("1"),
            reason="Contagem", created_by_user_id=ADMIN, created_by_name="Teste"))
        session.commit()
    assert "error=" in _post(admin, key="1", operacao="eliminar").headers["location"]
    assert len(_products(factory)) == 1


# ###################################################################################
# (4) CAPAS
# ###################################################################################
@pytest.mark.parametrize("content,message", [
    (b"<svg onload=alert(1)>", "não é uma imagem válida"),
    (_image()[:200], "não é uma imagem válida"),
    (_image(kind="GIF"), "não é uma imagem válida"),
])
def test_capa_que_nao_e_imagem_nao_grava_nada(admin, factory, _isolated, content, message):
    _refused(_post(admin, files=_cover(content), **BOOK), message)
    assert _products(factory) == [] and list(_isolated.iterdir()) == []


def test_capa_grande_demais(admin, factory, _isolated, monkeypatch):
    monkeypatch.setattr(covers, "MAX_PIXELS", 1000)
    _refused(_post(admin, files=_cover(_image()), **BOOK), "dimensões")
    monkeypatch.setattr(covers, "MAX_MB", 0)
    _refused(_post(admin, files=_cover(_image()), **BOOK), "0 MB")
    assert _products(factory) == [] and list(_isolated.iterdir()) == []


def test_capa_direita_sem_dados_da_fotografia(_isolated):
    buffer, exif = BytesIO(), Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Telemovel"
    Image.new("RGB", (400, 200), "red").save(buffer, "JPEG", exif=exif)
    url = covers.store_cover(BytesIO(buffer.getvalue()))
    with Image.open(_isolated / url.removeprefix(covers.COVER_URL_PREFIX)) as image:
        assert image.size == (200, 400) and not image.getexif()


def test_apagar_capa_nao_sai_da_pasta(_isolated):
    outside = _isolated.parent / "fora.webp"
    outside.write_bytes(b"x")
    for url in ("/static/bookstore/../fora.webp", str(outside), "/static/entities/a.png", "", None):
        covers.delete_cover(url)
    assert outside.exists()


# ###################################################################################
# (5) CATEGORIAS, AUTORES E EDITORAS
# ###################################################################################
@pytest.mark.parametrize("tab,kind", [("categorias", "category"), ("autores", "author"), ("editoras", "publisher")])
def test_listas_criar_editar_inativar_eliminar(admin, factory, tab, kind):
    _saved(_post(admin, tab, nome="  Vida   Cristã ", estado="ativo"))
    _refused(_post(admin, tab, nome="VIDA CRISTÃ"), "já existe")
    with factory() as session:
        row = session.scalars(select(BookstoreList)).one()
        assert (row.kind, row.name) == (kind, "Vida cristã" if kind == "category" else "Vida Cristã")
        session.add(BookstoreProduct(entity_id=IGREJA, number=1, title="A", price=1, **{f"{kind}_id": row.id}))
        session.commit()
    key = str(row.id)
    assert "error=" in _post(admin, tab, key, operacao="eliminar").headers["location"]
    _saved(_post(admin, tab, key, nome="Vida", estado="inativo"))
    assert "error=" in _post(admin, tab, key, operacao="eliminar").headers["location"]  # ainda usada no livro
    with factory() as session:
        session.delete(session.scalars(select(BookstoreProduct)).one())
        session.commit()
    _saved(_post(admin, tab, key, operacao="eliminar"))


@pytest.mark.parametrize("typed,expected", [
    ("KENNETH E. HAGIN", "Kenneth E. Hagin"), ("E. W. KENYON", "E. W. Kenyon"), ("t. l. osborn", "T. L. Osborn"),
    ("JOAO ROBERTO DE ALBUQUERQUE", "Joao Roberto de Albuquerque"), ("LUCIANO SUBIRÁ", "Luciano Subirá"),
    ("DA VINCI E FILHOS", "Da Vinci e Filhos"), ("ANTOINE DE SAINT-EXUPÉRY", "Antoine de Saint-Exupéry"),
    ("PATRICK O'BRIEN", "Patrick O'Brien"), ("THOMAS NELSON'S", "Thomas Nelson's"), ("PR. AUGUSTO", "Pr. Augusto"),
    ("RHEMA BRASIL PUBLICAC\u0327O\u0303ES", "Rhema Brasil Publicações"), ("EDITORA JCWE", "Editora Jcwe"),
])
def test_autores_e_editoras_com_maiuscula_em_cada_nome(factory, typed, expected):
    assert proper_name(typed) == proper_name(expected) == expected
    with factory() as session:
        for kind, name in (("author", expected), ("publisher", expected), ("supplier", typed)):
            assert save_item(session, IGREJA, kind, typed).name == name


def test_categoria_so_com_a_primeira_letra_maiuscula(admin, factory):
    def name():
        with factory() as session:
            return session.scalars(select(BookstoreList)).one()

    for typed in ("BÍBLIA", "bíblia", "ÓCULOS E bÍBLIAS"):
        key = str(name().id) if typed != "BÍBLIA" else ""
        _saved(_post(admin, "categorias", key, nome=typed, estado="ativo"))
        assert name().name == ("Óculos e bíblias" if "ÓCULOS" in typed else "Bíblia")


# ###################################################################################
# (6) PAGINA E REGRAS SOLTAS
# ###################################################################################
def test_a_barra_lateral_leva_aos_menus_do_genesis(admin):
    page = admin.get(URL).text
    assert '<a\n                    class="menu-item menu-item-module active"' in page.replace("\r\n", "\n")
    assert "/users/new?menu=administrativo" in page and "data-menu=" not in page
    assert page.count('class="table-limiter"') == 0 and "Abrir ponto de venda" in page


def test_titulo_do_livro_sai_escapado(admin):
    _saved(_post(admin, **{**BOOK, "titulo": '<script>alert("x")</script>'}))
    assert '<script>alert("x")' not in admin.get(URL, params={"tab": "livros", "editar": 1}).text


@pytest.mark.parametrize("value,expected", [
    ("", None), ("978-0-306-40615-7", ISBN), ("0 306 40615 2", ISBN), ("080442957x", "9780804429573"),
])
def test_isbn_fica_com_13_digitos(value, expected):
    assert normalize_isbn(value) == expected


@pytest.mark.parametrize("value", ["0306406153", "978030640615", "B00ABCDEFG", "1234567890128"])
def test_isbn_errado(value):
    with pytest.raises(CatalogError):
        normalize_isbn(value)


def test_preco():
    assert [parse_price(value) for value in ("12", "12,5", "12.50", " 0 €")] == [
        Decimal("12.00"), Decimal("12.50"), Decimal("12.50"), Decimal("0.00")]


def test_isbn_e_codigo_de_barras_bloqueiam_com_o_primeiro_movimento(admin, factory):
    _saved(_post(admin, **BOOK, isbn="9788578607791"))
    _saved(_post(admin, key="1", **BOOK, isbn=ISBN))  # ainda sem movimentos
    with factory() as session:
        register_purchase(
            session, IGREJA, HeaderInput("Loja", today().isoformat()), [LineInput(1, "5", "4,00")], Actor(ADMIN, "Teste"))
        session.commit()

    def field(name):
        page = admin.get(URL, params={"tab": "livros", "editar": "1"}).text
        return re.search(rf'<input id="editar-{name}"[^>]*>', page).group(0)

    assert "readonly" in field("isbn") and "readonly" not in field("codigo_barras")
    for isbn in ("9788578607791", ""):
        response = _post(admin, key="1", **BOOK, isbn=isbn)
        _refused(response, "já não pode mudar")
        assert f'value="{ISBN}"' in response.text
    # O que estava vazio preenche-se uma vez; o resto do livro continua a mudar.
    _saved(_post(admin, key="1", **(BOOK | {"preco": "15"}), isbn=ISBN, codigo_barras="ART-1"))
    _refused(_post(admin, key="1", **BOOK, isbn=ISBN, codigo_barras="ART-2"), "já não pode mudar")
    assert (_products(factory)[0].isbn, _products(factory)[0].barcode) == (ISBN, "ART-1")
