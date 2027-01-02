"""Livraria, Scanner: as fotografias de um livro preenchem o formulario. docs/specs/livraria-pos-v1.md

O servico de leitura e de mentira, mas o SDK e o verdadeiro: o pedido e a resposta passam por ele. Livros inventados.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import replace
from decimal import Decimal
from io import BytesIO

import anthropic
import httpx2
import pytest
from PIL import Image
from sqlalchemy import select

from appgenesis.config.settings import settings
from appgenesis.models import BookstoreList, BookstoreProduct
from appgenesis.modules.bookstore import book_scan, covers
from appgenesis.modules.bookstore.book_scan import Box, check_codes, crop_cover
from appgenesis.routes.bookstore import access

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, SEM_PERFIL, client, factory,
)

URL = "/livraria/catalogo"
ORIGIN = {"Origin": "http://testserver"}
ISBN, OTHER_ISBN, BARCODE = "9780306406157", "9783161484100", "7891234567895"
BOOK = {"title": "A Fé", "author": "Ana Exemplo", "publisher": "Editora Um", "codes": [ISBN], "cover_box": None}


def _photo(size=(900, 1200), color="red"):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, "JPEG")
    return buffer.getvalue()


@pytest.fixture()
def reader(monkeypatch, tmp_path):
    """O servico: `reader["answer"]` e o que ele le; `status` e `stop` simulam falhas. Guarda os pedidos."""
    state = {"answer": BOOK, "status": 200, "stop": "end_turn", "text": None, "asked": []}

    def handle(request):
        state["asked"].append(request)
        if state["status"] == "timeout":
            raise httpx2.ReadTimeout("demorou", request=request)
        if state["status"] != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "segredo interno"}}
            return httpx2.Response(state["status"], json=error, headers={"x-should-retry": "false"})
        text = json.dumps(state["answer"]) if state["text"] is None else state["text"]
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": book_scan.MODEL,
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": state["stop"], "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 5},
        })

    real = anthropic.Anthropic

    def client_with_fake_network(**values):
        http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle))
        return real(**{**values, "max_retries": 0}, http_client=http)

    monkeypatch.setattr(book_scan.anthropic, "Anthropic", client_with_fake_network)
    monkeypatch.setattr(book_scan, "settings", replace(settings, ANTHROPIC_API_KEY="chave-de-teste"))
    monkeypatch.setattr(covers, "settings", replace(settings, BOOKSTORE_COVERS_DIR=tmp_path))
    return state


@pytest.fixture()
def admin(client):
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    return client


def _scan(client, back=False, front=None):
    files = {"capa": ("capa.jpg", front or _photo(), "image/jpeg")}
    if back:
        files["contracapa"] = ("contracapa.jpg", _photo(), "image/jpeg")
    return client.post(f"{URL}/scanner", files=files, headers=ORIGIN)


def _read(client, **values):
    answer = _scan(client, **values)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _add(factory, *rows):
    with factory() as session:
        session.add_all(rows)
        session.commit()
        return [row.id for row in rows]


def _product(entity_id=IGREJA, number=1, **values):
    return BookstoreProduct(**{
        "entity_id": entity_id, "number": number, "title": "Outro livro", "price": Decimal("10"), **values})


def _save(client, key="", **values):
    data = {"titulo": "A Fé", "preco": "10", "estado": "ativo", **values}
    return client.post(URL, params={"tab": "livros", **({"editar": key} if key else {})}, data=data, headers=ORIGIN)


def _names(factory):
    with factory() as session:
        return {(row.kind, row.name) for row in session.scalars(select(BookstoreList))}


# ###################################################################################
# (1) O QUE SE ACEITA DA LEITURA
# ###################################################################################
@pytest.mark.parametrize(("codes", "expected"), [
    ([], ((), "", False)),
    (["978-0-306-40615-7", "0306406152"], ((ISBN,), "", False)),
    ([ISBN, OTHER_ISBN], ((ISBN, OTHER_ISBN), "", False)),
    ([BARCODE, ISBN], ((ISBN,), BARCODE, False)),
    (["9780306406158"], ((), "", True)),
    (["9780306406158", ISBN], ((ISBN,), "", False)),
])
def test_so_entram_codigos_com_o_digito_certo(codes, expected):
    assert check_codes(codes) == expected


@pytest.mark.parametrize(("box", "size"), [
    (Box(left=100, top=100, right=500, bottom=700), (400, 600)),
    (Box(left=-50, top=0, right=9999, bottom=600), (600, 400)),  # cortada pelos limites: 900x600
    (None, (600, 800)),
    (Box(left=500, top=100, right=100, bottom=700), (600, 800)),
    (Box(left=0, top=0, right=50, bottom=50), (600, 800)),
])
def test_recorte_da_capa(box, size):
    with Image.open(BytesIO(crop_cover(Image.new("RGB", (900, 1200)), box))) as image:
        assert image.size == size and image.format == "WEBP"


# ###################################################################################
# (2) LER
# ###################################################################################
def test_ler_um_livro_novo(admin, factory, reader, caplog):
    caplog.set_level("INFO", logger="uvicorn.error")
    author, = _add(factory, BookstoreList(entity_id=IGREJA, kind="author", name="ana exemplo", is_active=True))
    _add(factory, BookstoreList(entity_id=OUTRA, kind="publisher", name="Editora Um", is_active=True))
    book = _read(admin, back=True)
    assert (book["existing"], book["titulo"], book["isbn"], book["notes"]) == (None, "A Fé", ISBN, [])
    assert book["autor"] == {"value": str(author)}
    # A editora da outra entidade nao conta.
    assert book["editora"] == {"value": "novo:Editora Um", "label": "Editora Um", "similar": None}
    with Image.open(BytesIO(base64.b64decode(book["capa"].split(",")[1]))) as image:
        assert image.format == "WEBP"
    assert "10 tokens lidos, 5 escritos" in caplog.text
    request, = reader["asked"]
    body = json.loads(request.content)
    assert request.headers["authorization"] == "Bearer chave-de-teste"
    # O Haiku nao aceita o parametro fallbacks.
    assert body["model"] == "claude-haiku-5-5" and "fallbacks" not in body and "anthropic-beta" not in request.headers
    assert body["output_config"]["effort"] == "low" and body["output_config"]["format"]["type"] == "json_schema"
    images = [block for block in body["messages"][0]["content"] if block["type"] == "image"]
    assert len(images) == 2
    # Nada ficou gravado.
    with factory() as session:
        assert session.scalars(select(BookstoreProduct)).all() == []


def test_nome_parecido_e_so_sugestao_e_inativo_fica_de_fora(admin, factory, reader):
    similar, _ = _add(
        factory, BookstoreList(entity_id=IGREJA, kind="author", name="Ana B. Exemplo", is_active=True),
        BookstoreList(entity_id=IGREJA, kind="publisher", name="Editora Um", is_active=False))
    reader["answer"] = {**BOOK, "author": "ANA EXEMPLO"}
    book = _read(admin)
    assert book["autor"] == {
        "value": "novo:Ana Exemplo", "label": "Ana Exemplo",
        "similar": {"value": str(similar), "label": "Ana B. Exemplo"}}
    assert book["editora"] is None and "inativos" in book["notes"][0]


@pytest.mark.parametrize("values", [{"isbn": ISBN}, {"isbn": ISBN, "is_active": False}, {"barcode": ISBN}])
def test_livro_que_ja_existe_abre_esse(admin, factory, reader, values):
    _add(factory, _product(number=7, **values))
    book = _read(admin)
    assert set(book) == {"existing"} and "editar=7" in book["existing"]["url"]


def test_o_mesmo_isbn_noutra_entidade_nao_conta(admin, factory, reader):
    _add(factory, _product(OUTRA, isbn=ISBN))
    assert _read(admin)["existing"] is None


def test_codigo_brasileiro_mesmo_titulo_e_codigos_por_confirmar(admin, factory, reader):
    _add(factory, _product(number=3, title="A FE"))
    reader["answer"] = {**BOOK, "codes": [BARCODE]}
    book = _read(admin)
    assert (book["isbn"], book["codigo_barras"]) == ("", BARCODE) and "editar=3" in book["sameTitle"]["url"]
    reader["answer"] = {**BOOK, "codes": [ISBN, OTHER_ISBN]}
    book = _read(admin)
    assert book["isbn"] == "" and "mais do que um ISBN" in book["notes"][0]
    reader["answer"] = {**BOOK, "codes": ["9780306406158"]}
    book = _read(admin)
    assert book["isbn"] == "" and "não ficou legível" in book["notes"][0]


# ###################################################################################
# (3) FALHAS E ACESSO
# ###################################################################################
@pytest.mark.parametrize(("values", "message"), [
    ({"stop": "refusal"}, "Não consegui ler"), ({"stop": "max_tokens", "text": '{"title": "A'}, "Não consegui ler"),
    ({"stop": "schema_enforcement_failed", "text": ""}, "Não consegui ler"),
    ({"answer": {**BOOK, "title": None, "codes": []}}, "Não consegui ler"),
    ({"status": 401}, "Avise o administrador"), ({"status": 400}, "Avise o administrador"),
    ({"status": 429}, "não respondeu"), ({"status": 529}, "não respondeu"), ({"status": "timeout"}, "não respondeu"),
])
def test_falha_do_servico_diz_o_que_fazer(admin, reader, values, message):
    reader.update(values)
    answer = _scan(admin)
    assert answer.status_code == 422 and message in answer.json()["error"]
    assert "segredo" not in answer.text and "chave-de-teste" not in answer.text


def test_ficheiro_errado_nem_chega_ao_servico(admin, reader):
    assert "não é uma imagem" in _scan(admin, front=b"<html>").json()["error"]
    empty = admin.post(f"{URL}/scanner", headers=ORIGIN)
    assert empty.status_code == 422 and "capa" in empty.json()["error"]
    assert reader["asked"] == []


def test_so_quem_cria_livros_usa_o_scanner(admin, reader, monkeypatch):
    assert "data-book-scan-open" in admin.get(URL).text
    assert "data-book-scan-open" not in admin.get(URL, params={"tab": "autores"}).text
    with monkeypatch.context() as patch:
        patch.setattr(access, "menu_actions", lambda *_args: frozenset({"exibir", "editar"}))
        assert "data-book-scan-open" not in admin.get(URL).text and _scan(admin).status_code == 403
    admin.get(f"/test-login/{SEM_PERFIL}/{IGREJA}")
    assert _scan(admin).status_code == 403
    assert reader["asked"] == []


def test_sem_chave_o_scanner_nao_aparece(admin, reader, monkeypatch):
    monkeypatch.setattr(book_scan, "settings", replace(settings, ANTHROPIC_API_KEY=""))
    assert "data-book-scan" not in admin.get(URL).text
    assert "não está ligado" in _scan(admin).json()["error"]
    assert reader["asked"] == []


# ###################################################################################
# (4) GUARDAR
# ###################################################################################
def test_autor_e_editora_novos_entram_com_o_livro(admin, factory, reader):
    saved = _save(admin, autor="novo:ANA EXEMPLO", editora="novo:Editora Um", origem="scanner")
    assert saved.status_code == 303 and "scanner=1" in saved.headers["location"]
    assert _names(factory) == {("author", "Ana Exemplo"), ("publisher", "Editora Um")}
    # Entretanto o nome ja existe: usa-se o mesmo.
    again = _save(admin, titulo="Outro", autor="novo:ana exemplo")
    assert again.status_code == 303 and "scanner" not in again.headers["location"]
    with factory() as session:
        assert len({row.author_id for row in session.scalars(select(BookstoreProduct))}) == 1
    assert len(_names(factory)) == 2


def test_com_um_erro_nada_fica_gravado_e_o_nome_novo_nao_se_perde(admin, factory, reader):
    refused = _save(admin, autor="novo:Ana <b>", preco="x", origem="scanner")
    assert refused.status_code == 422 and _names(factory) == set()
    assert re.search(r'<option value="novo:Ana &lt;b&gt;"[^>]* selected>Ana &lt;b&gt; \(novo\)</option>', refused.text)
    assert 'name="origem" value="scanner"' in refused.text and "A capa não ficou guardada" in refused.text
    assert "A capa não ficou guardada" not in _save(admin, preco="x").text


def test_nome_inativo_e_quem_so_edita(admin, factory, reader, monkeypatch):
    _add(factory, BookstoreList(entity_id=IGREJA, kind="author", name="Ana", is_active=False), _product())
    assert "nos inativos" in _save(admin, autor="novo:Ana").text
    monkeypatch.setattr(access, "menu_actions", lambda *_args: frozenset({"exibir", "editar"}))
    assert _save(admin, key="1", autor="novo:Rui").status_code == 403
    assert _save(admin, key="1").status_code == 303
    assert _names(factory) == {("author", "Ana")}
