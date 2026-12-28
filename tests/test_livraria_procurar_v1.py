"""Livraria: procurar o ISBN e a capa no site do fornecedor, sem rede. docs/specs/livraria-pos-v1.md

As lojas, os livros e as imagens sao inventados.
"""

from __future__ import annotations

import gzip
import ipaddress
import json
import socket
import threading
import time
from io import BytesIO

import pytest
from PIL import Image

from appgenesis.models import BookstoreList
from appgenesis.modules.bookstore import store_search, web_fetch
from appgenesis.modules.bookstore.catalog import CatalogError, normalize_website
from appgenesis.modules.bookstore.store_search import Page, SearchError, rank, read_page, search
from appgenesis.modules.bookstore.web_fetch import FetchError, fetch
from appgenesis.routes.bookstore import book_search

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, SEM_PERFIL, client, factory,
)

SITE = "https://loja.example.com"
A, B = "9780306406157", "9783161484100"
URL = "/livraria/catalogo"
ORIGIN = {"Origin": "http://testserver"}


def _image():
    buffer = BytesIO()
    Image.new("RGB", (60, 90), "red").save(buffer, "PNG")
    return buffer.getvalue()


def _product(slug, name="Livro", **values):
    page = f"{SITE}/produtos/{slug}/"
    return {"@type": "Product", "mainEntityOfPage": {"@id": page}, "name": name, **values}


def _html(*products, body="", meta=""):
    blocks = "".join(f'<script type="application/ld+json">{json.dumps(item)}</script>' for item in products)
    return f"<html><head>{meta}{blocks}</head><body>{body}</body></html>"


def _read(slug, *products, **values):
    return read_page(_html(*products, **values), Page(f"{SITE}/produtos/{slug}/"))


def _sitemap(*slugs):
    rows = "".join(
        f"<url><loc>{SITE}/produtos/{slug}/</loc><i:image><i:loc>http://cdn.example.com/{slug}.png</i:loc></i:image></url>"
        for slug in slugs
    )
    return (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        f'xmlns:i="http://www.google.com/schemas/sitemap-image/1.1">{rows}</urlset>'
    )


@pytest.fixture()
def web(monkeypatch):
    """Um site de mentira: endereco -> texto, bytes ou codigo de erro. Guarda o que foi pedido."""
    pages, asked = {f"{SITE}/robots.txt": "User-agent: *\nDisallow: /search/\n"}, []

    def fake(url, *, max_bytes, deadline):
        asked.append(url)
        content = pages.get(url, 404)
        if isinstance(content, int):
            raise FetchError("O site não respondeu.", content)
        return (content.encode() if isinstance(content, str) else content), url

    monkeypatch.setattr(store_search, "fetch", fake)
    monkeypatch.setattr(book_search, "fetch", fake)
    store_search._cache.clear()
    pages["asked"] = asked
    return pages


# ###################################################################################
# (1) LER A PAGINA
# ###################################################################################
def test_o_isbn_do_livro_relacionado_nao_conta():
    found = _read("fe", _product("outro", sku=B), _product("fe", "A F&eacute;", sku=A), body=f"ISBN: {A}")
    assert (found.title, found.isbns) == ("A Fé", (A,))
    # Sem ISBN no proprio, o do relacionado continua de fora.
    assert _read("fe", _product("outro", sku=B), _product("fe")).isbns == ()


@pytest.mark.parametrize("text", [
    f"Autor ISBN: {A} Páginas: 144", "ISBN-13: 978-0-306-40615-7", "ISBN&nbsp;<b>0-306-40615-2</b> 144 páginas",
])
def test_isbn_com_etiqueta_no_texto(text):
    assert _read("fe", _product("fe"), body=text).isbns == (A,)


def test_isbn_repetido_conta_uma_vez_e_diferente_fica_por_confirmar():
    assert _read("fe", _product("fe", sku=A, description=f"ISBN: {A}")).isbns == (A,)
    assert _read("fe", _product("fe", sku=A, description=f"ISBN: {B}")).isbns == (A, B)


def test_codigos_que_nao_sao_isbn_ficam_de_fora():
    product = _product("fe", sku="0306406152", gtin13="9780306406150")  # codigo interno; digito errado
    assert _read("fe", product, body="Telefone 9780306406157").isbns == ()


def test_pagina_que_nao_e_de_produto_nao_e_resultado():
    assert _read("sobre", {"@type": "WebPage", "name": "Sobre"}) is None
    assert read_page(_html(body="{"), Page(SITE)) is None
    meta = '<meta property="og:type" content="loja:product"><meta property="og:title" content="Só etiquetas">'
    assert _read("fe", meta=meta).title == "Só etiquetas"


# ###################################################################################
# (2) ESCOLHER PELO TITULO
# ###################################################################################
def _slugs(title, *slugs):
    return [page.url.rsplit("/", 2)[1] for page in rank(title, tuple(Page(f"{SITE}/produtos/{s}/") for s in slugs))]


def test_o_titulo_mais_parecido_vem_primeiro():
    assert _slugs("A FÉ PARA REMOVER MONTANHAS", "montanhas-de-minas", "a-fe-para-remover-montanhas", "receitas")[0] == (
        "a-fe-para-remover-montanhas")
    assert _slugs("3 CHAVES PARA O DE ATOS", "3-chaves-para-o-livro-de-atos", "atos") [0] == "3-chaves-para-o-livro-de-atos"
    assert _slugs("ORASAO", "oracao", "receitas") == ["oracao"]
    assert _slugs("Tesouraria", "oracao", "receitas") == []
    assert len(_slugs("fe", *(f"fe-{n}" for n in range(9)))) == 5


# ###################################################################################
# (3) PESQUISA NO SITE
# ###################################################################################
def test_pesquisa_usa_a_lista_do_site_e_guarda_a(web):
    web[f"{SITE}/sitemap.xml"] = _sitemap("a-fe", "a-paz")
    web[f"{SITE}/produtos/a-fe/"] = _html(_product("a-fe", "A Fé", sku=A, image="https://cdn.example.com/pequena.png"))
    found, incomplete = search(SITE, "A fé")
    assert not incomplete
    assert [(item.title, item.isbns, item.image) for item in found] == [
        ("A Fé", (A,), "https://cdn.example.com/a-fe.png")]
    assert web["asked"] == [f"{SITE}/robots.txt", f"{SITE}/sitemap.xml", f"{SITE}/produtos/a-fe/"]
    search(SITE, "A fé")
    assert web["asked"].count(f"{SITE}/sitemap.xml") == 1


def test_indice_de_sitemaps_e_paginas_de_outro_site(web):
    web[f"{SITE}/robots.txt"] = f"User-agent: *\nDisallow:\nSitemap: {SITE}/mapa.xml\n"
    web[f"{SITE}/mapa.xml"] = (
        f"<sitemapindex><sitemap><loc>{SITE}/blog.xml</loc></sitemap>"
        f"<sitemap><loc>{SITE}/produtos.xml</loc></sitemap></sitemapindex>")
    web[f"{SITE}/produtos.xml"] = _sitemap("a-fe").replace("</urlset>", "<url><loc>https://outro.example.org/a-fe/</loc></url></urlset>")
    web[f"{SITE}/produtos/a-fe/"] = _html(_product("a-fe", "A Fé"))
    assert [item.title for item in search(SITE, "fé")[0]] == ["A Fé"]
    assert web["asked"][2] == f"{SITE}/produtos.xml"
    assert not any("outro.example.org" in url for url in web["asked"])


def test_respeita_o_robots(web):
    web[f"{SITE}/robots.txt"] = "User-agent: *\nDisallow: /produtos/\n"
    web[f"{SITE}/sitemap.xml"] = _sitemap("a-fe")
    assert search(SITE, "fé") == ([], False)
    assert f"{SITE}/produtos/a-fe/" not in web["asked"]
    store_search._cache.clear()
    web[f"{SITE}/robots.txt"] = 403
    with pytest.raises(SearchError, match="não permite"):
        search(SITE, "fé")


@pytest.mark.parametrize(("content", "message"), [
    (404, "não publica a lista"), ("<html>", "não publica a lista"), (_sitemap(), "não publica a lista"),
    ('<!DOCTYPE a [<!ENTITY b "c">]><urlset>&b;</urlset>', "não publica a lista"), (0, "não respondeu"),
])
def test_site_sem_lista_diz_o_motivo(web, content, message):
    web[f"{SITE}/sitemap.xml"] = content
    with pytest.raises(SearchError, match=message):
        search(SITE, "fé")


def test_pagina_em_baixo_e_erro_e_nao_falta_de_resultados(web):
    web[f"{SITE}/sitemap.xml"] = _sitemap("a-fe")
    web[f"{SITE}/produtos/a-fe/"] = 500
    with pytest.raises(SearchError, match="não respondeu"):
        search(SITE, "fé")
    web[f"{SITE}/sitemap.xml"] = _sitemap("a-fe", "fe-viva")
    web[f"{SITE}/produtos/fe-viva/"] = _html(_product("fe-viva", "Fé viva"))
    store_search._cache.clear()
    found, incomplete = search(SITE, "fé")
    assert [item.title for item in found] == ["Fé viva"] and incomplete
    with pytest.raises(SearchError, match="título"):
        search(SITE, " - ")


# ###################################################################################
# (4) A REDE INTERNA DO SERVIDOR FICA FECHADA
# ###################################################################################
class _Response:
    def __init__(self, status=200, body=b"", location=""):
        self.status, self._body, self.headers = status, body, {"Location": location}

    def read1(self, size):
        part, self._body = self._body[:size], self._body[size:]
        return part


@pytest.fixture()
def wire(monkeypatch):
    """Nomes e respostas de mentira. Devolve (dns, respostas, ligacoes feitas)."""
    dns, responses, opened = {"loja.example.com": ["93.184.216.34"]}, [], []

    def resolve(host, port, *_args):
        if host not in dns:
            raise OSError("sem nome")
        return [(2, 1, 6, "", (address, port)) for address in dns[host]]

    class Connection:
        sock = None

        def __init__(self, host, address, timeout):
            opened.append((host, address))

        def request(self, *_args, **_kwargs):
            pass

        def getresponse(self):
            return responses.pop(0)

        def abort(self):
            pass

        close = abort

    monkeypatch.setattr(web_fetch.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(web_fetch, "_PinnedConnection", Connection)
    return dns, responses, opened


def _fetch(url=SITE, max_bytes=100, seconds=5.0):
    return fetch(url, max_bytes=max_bytes, deadline=time.monotonic() + seconds)


@pytest.mark.parametrize("url", [
    "http://loja.example.com/", "file:///etc/passwd", "https://169.254.169.254/", "https://localhost/", "https://[::1]/",
    "https://ana@loja.example.com/", "https://loja.example.com:8000/", "https://2130706433/", "https://", "https://[",
    "https://loja.example.com:abc/",
])
def test_enderecos_que_nunca_se_abrem(wire, url):
    with pytest.raises(FetchError):
        _fetch(url)
    assert wire[2] == []


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "172.18.0.2", "100.64.0.1", "224.0.0.1", "0.0.0.0"])
def test_nome_publico_que_aponta_para_a_rede_interna(wire, address):
    assert ipaddress.ip_address(address)
    wire[0]["loja.example.com"] = ["93.184.216.34", address]
    with pytest.raises(FetchError, match="público"):
        _fetch()
    assert wire[2] == []


def test_liga_ao_ip_verificado_e_verifica_cada_redirecionamento(wire):
    dns, responses, opened = wire
    dns["dentro.example.com"] = ["169.254.169.254"]
    responses += [_Response(301, location="/novo"), _Response(302, location="https://dentro.example.com/")]
    with pytest.raises(FetchError, match="público"):
        _fetch()
    assert opened == [("loja.example.com", "93.184.216.34")] * 2
    responses[:] = [_Response(302, location="http://loja.example.com/")]
    with pytest.raises(FetchError):
        _fetch()
    responses[:] = [_Response(302, location="/x")] * 9
    with pytest.raises(FetchError, match="demasiadas vezes"):
        _fetch()


def test_limites_de_tamanho_e_de_tempo(wire):
    _, responses, _ = wire
    responses += [_Response(body=gzip.compress(b"ola")), _Response(body=b"x" * 101), _Response(body=gzip.compress(b"x" * 5000)), _Response(500)]
    assert _fetch()[0] == b"ola"
    for message in ("grande", "grande", "erro 500"):
        with pytest.raises(FetchError, match=message):
            _fetch()
    with pytest.raises(FetchError, match="demorou"):
        _fetch(seconds=0)


@pytest.mark.parametrize("head", [b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n", b"HTTP/1.1 200 OK\r\nX-Lento: "])
def test_site_que_responde_a_conta_gotas_nao_prende_o_servidor(monkeypatch, head):
    """Ligacao verdadeira a um servidor local, sem TLS: um byte de cada vez, no corpo ou nos cabecalhos."""
    server, stop = socket.create_server(("127.0.0.1", 0)), threading.Event()

    def drip():
        peer, _ = server.accept()
        with peer:
            peer.recv(4096)
            try:
                peer.sendall(head)
                while not stop.wait(0.05):
                    peer.sendall(b"x")
            except OSError:
                pass

    class Plain(web_fetch._PinnedConnection):
        def connect(self):
            self.sock = socket.create_connection(server.getsockname(), self.timeout)

    monkeypatch.setattr(web_fetch, "_public_address", lambda _host: "127.0.0.1")
    monkeypatch.setattr(web_fetch, "_PinnedConnection", Plain)
    threading.Thread(target=drip, daemon=True).start()
    threading.Timer(6, stop.set).start()
    started = time.monotonic()
    try:
        with pytest.raises(FetchError):
            _fetch(max_bytes=10**6, seconds=0.6)
        assert time.monotonic() - started < 3
    finally:
        stop.set()
        server.close()


# ###################################################################################
# (5) ECRA
# ###################################################################################
def _supplier(factory, entity_id=IGREJA, website=SITE, is_active=True):
    with factory() as session:
        row = BookstoreList(entity_id=entity_id, kind="supplier", name="Loja", website=website, is_active=is_active)
        session.add(row)
        session.commit()
        return row.id


@pytest.fixture()
def admin(client):
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    return client


@pytest.mark.parametrize(("typed", "saved"), [
    ("", None), ("Loja.Example.com", SITE), ("http://loja.example.com/livros?a=1", SITE), (f"{SITE}/", SITE),
])
def test_o_site_guarda_se_so_com_o_endereco(typed, saved):
    assert normalize_website(typed) == saved


@pytest.mark.parametrize("typed", ["loja", "ftp://loja.example.com", "https://10.0.0.1", "loja.example.com:8080", "a b.com"])
def test_site_invalido(typed):
    with pytest.raises(CatalogError, match="endereço válido"):
        normalize_website(typed)


def test_fornecedor_com_site_aparece_no_livro_e_nas_compras(admin, factory):
    assert "indique o site de um" in admin.get(URL).text
    saved = admin.post(
        URL, params={"tab": "fornecedores"}, data={"nome": "Loja Nova", "site": "loja.example.com"}, headers=ORIGIN)
    assert "success=" in saved.headers["location"]
    page = admin.get(URL, params={"tab": "fornecedores"}).text
    assert "Fornecedores ativos" in page and "loja.example.com</td>" in page
    book = admin.get(URL).text
    assert "data-book-search-button" in book and ">Loja Nova</option>" in book
    assert '<option value="Loja Nova">' in admin.get("/livraria/compras").text
    wrong = admin.post(URL, params={"tab": "fornecedores"}, data={"nome": "Outra", "site": "loja"}, headers=ORIGIN)
    assert wrong.status_code == 422 and "endereço válido" in wrong.text and 'value="loja"' in wrong.text
    # Uma editora nao tem site, mesmo que o pedido o traga.
    admin.post(URL, params={"tab": "editoras"}, data={"nome": "Editora", "site": "loja.example.com"}, headers=ORIGIN)
    with factory() as session:
        assert {row.name: row.website for row in session.query(BookstoreList)} == {"Loja Nova": SITE, "Editora": None}


def test_procurar_devolve_a_capa_pelo_servidor(admin, factory, web):
    web[f"{SITE}/sitemap.xml"] = _sitemap("a-fe")
    web[f"{SITE}/produtos/a-fe/"] = _html(_product("a-fe", "A Fé", sku=A))
    web["https://cdn.example.com/a-fe.png"] = _image()
    answer = admin.get(f"{URL}/procurar", params={"fornecedor": _supplier(factory), "titulo": "a fe"})
    assert answer.status_code == 200, answer.text
    (result,) = answer.json()["results"]
    assert (result["title"], result["isbns"]) == ("A Fé", [A]) and "cdn.example.com" not in answer.text
    cover = admin.get(f"{URL}/procurar/capa", params={"token": result["cover"]})
    assert (cover.status_code, cover.headers["content-type"]) == (200, "image/webp")
    with Image.open(BytesIO(cover.content)) as image:
        assert image.size == (60, 90)

    web["https://cdn.example.com/a-fe.png"] = b"<html>"
    assert "não é uma imagem" in admin.get(f"{URL}/procurar/capa", params={"token": result["cover"]}).json()["error"]
    asked = len(web["asked"])
    foreign = book_search._signer.dumps([OUTRA, "https://cdn.example.com/a-fe.png"])
    for token in ("", "https://cdn.example.com/a-fe.png", f"{result['cover']}x", foreign):
        assert admin.get(f"{URL}/procurar/capa", params={"token": token}).status_code == 404
    assert len(web["asked"]) == asked


def test_procurar_so_com_acesso_e_com_um_fornecedor_da_entidade(admin, factory, web):
    def status(supplier):
        return admin.get(f"{URL}/procurar", params={"fornecedor": supplier, "titulo": "fe"}).status_code

    own = _supplier(factory)
    assert (status(""), status("x"), status(_supplier(factory, OUTRA))) == (404, 404, 404)
    with factory() as session:
        session.get(BookstoreList, own).is_active = False
        session.commit()
    assert status(own) == 422
    admin.get(f"/test-login/{SEM_PERFIL}/{IGREJA}")
    refused = admin.get(f"{URL}/procurar/capa", params={"token": book_search._signer.dumps([IGREJA, SITE])})
    assert status(own) == refused.status_code == 403
    assert web["asked"] == []


def test_quem_so_ve_nao_procura(admin, factory, web, monkeypatch):
    from appgenesis.routes.bookstore import access

    supplier = _supplier(factory)
    monkeypatch.setattr(access, "menu_actions", lambda *_args: frozenset({"exibir"}))
    answer = admin.get(f"{URL}/procurar", params={"fornecedor": supplier, "titulo": "fe"})
    assert answer.status_code == 403 and "permissão" in answer.json()["error"]
    assert web["asked"] == []
