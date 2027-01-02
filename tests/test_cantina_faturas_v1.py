"""Cantina: faturas enviadas, lidas por um servico simulado e registadas como compra. docs/specs/cantina-pos-v1.md"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

import anthropic
import httpx2
import pytest
from PIL import Image
from sqlalchemy import select

from appgenesis.config.settings import settings
from appgenesis.models import (
    CanteenInvoice, CanteenInvoiceAlias, CanteenInvoiceFile, CanteenProduct, CanteenPurchase, CanteenPurchaseLine,
)
from appgenesis.modules.bookstore import book_scan
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.canteen import invoice_scan, invoices
from appgenesis.modules.canteen.catalog import ProductInput, save_product
from appgenesis.modules.canteen.invoice_scan import ReadLine, Reading, paid_values, valid_barcode
from appgenesis.modules.canteen.purchases import HeaderInput, void_purchase
from appgenesis.modules.canteen.stock import Actor

from test_cantina_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, IGREJA, OUTRA, VENDEDOR, client, enter, factory,
)

URL = "/cantina/compras"
ORIGIN = {"Origin": "http://testserver"}
EAN, OTHER_EAN = "5601234567892", "5449000000996"
WHO = Actor(ADMIN, "Admin")


def _line(text="COCA COLA 33CL", amount=12.0, **values):
    return {
        "text": text, "quantity": 1, "by_weight": False, "units_per_package": 1, "amount": amount, "discount": None,
        "vat_rate": 23, "barcode": None, "product_number": None, "clean_name": "Coca-Cola", **values}


def _reading(*lines, **values):
    return {
        "supplier": "RECHEIO SA", "supplier_tax_id": "500145415", "issued_on": "2026-12-20",
        "invoice_number": "FT 1/22", "total": None, "prices_include_vat": True, "discount": None,
        "lines": list(lines), **values}


def _photo(size=(600, 900)):
    buffer = BytesIO()
    Image.new("RGB", size, "white").save(buffer, "JPEG")
    return buffer.getvalue()


@pytest.fixture()
def reader(monkeypatch):
    """O servico: `answer` e o que ele le; `status`, `stop` e `message` simulam falhas. Guarda os pedidos."""
    state = {"answer": _reading(_line()), "status": 200, "stop": "end_turn", "message": "segredo interno", "asked": []}

    def handle(request):
        state["asked"].append(json.loads(request.content))
        if state["status"] != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": state["message"]}}
            return httpx2.Response(state["status"], json=error, headers={"x-should-retry": "false"})
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": invoice_scan.MODEL,
            "content": [{"type": "text", "text": json.dumps(state["answer"])}],
            "stop_reason": state["stop"], "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 5},
        })

    real = anthropic.Anthropic

    def client_with_fake_network(**values):
        http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle))
        return real(**{**values, "max_retries": 0}, http_client=http)

    monkeypatch.setattr(anthropic, "Anthropic", client_with_fake_network)
    for module in (book_scan, invoice_scan):
        monkeypatch.setattr(module, "settings", replace(settings, ANTHROPIC_API_KEY="chave-de-teste"))
    return state


@pytest.fixture()
def admin(client):  # noqa: F811
    return enter(client)


def _product(factory, title="Coca-Cola", barcode=OTHER_EAN, **values):  # noqa: F811
    with factory() as session:
        row = save_product(session, IGREJA, ProductInput(**{"title": title, "barcode": barcode, "price": "1", **values}))
        session.commit()
        return row.number


def _send(client, *contents):  # noqa: F811
    files = [("ficheiro", ("fatura", content, "image/jpeg")) for content in contents or (_photo(),)]
    return client.post(f"{URL}/faturas", files=files, headers=ORIGIN, follow_redirects=False)


def _form(*lines, **values):
    """Cada linha: (destino, valor[, outros campos])."""
    data = {
        "operacao": "registar", "fornecedor": "Recheio", "data": "2026-12-20", "fatura": "FT 1/22", "total": "12,00",
        **values}
    columns = {key: [] for key in (
        "destino", "quantidade", "unidades", "valor", "texto", "peso", "nome", "codigo", "preco", "vende")}
    for choice, paid, *extra in lines:
        row = {
            "destino": str(choice), "quantidade": "1", "unidades": "1", "valor": paid, "texto": "COCA COLA 33CL",
            "vende": "sim", **(extra[0] if extra else {})}
        for key, column in columns.items():
            column.append(row.get(key, ""))
    return {**data, **columns}


def _save(client, data, number=1):  # noqa: F811
    return client.post(f"{URL}/faturas/{number}", data=data, headers=ORIGIN, follow_redirects=False)


def _all(factory, model):  # noqa: F811
    with factory() as session:
        return session.scalars(select(model)).all()


def _one(factory, model):  # noqa: F811
    rows = _all(factory, model)
    assert len(rows) == 1
    return rows[0]


# ###################################################################################
# (1) CONTAS
# ###################################################################################
def _paid(*lines, **values):
    return paid_values(Reading(**_reading(*lines, **values)))


def test_talao_com_iva_e_desconto_na_linha():
    assert _paid(_line(amount=10.5, discount=1.5), _line(amount=3), total=12) == [Decimal("9.00"), Decimal("3.00")]


def test_fatura_sem_iva_com_desconto_global_reparte_por_todas_as_linhas():
    # 100 a 23% e 50 a 6%, menos 10% da fatura: 110,70 + 47,70.
    paid = _paid(
        _line(amount=100), _line(amount=50, vat_rate=6), prices_include_vat=False, discount=15, total=158.40)
    assert paid == [Decimal("110.70"), Decimal("47.70")]


def test_centimos_do_arredondamento_ficam_na_linha_mais_cara():
    paid = _paid(*[_line(amount=3.33) for _ in range(2)], _line(amount=5), prices_include_vat=False, total=14.34)
    assert sum(paid) == Decimal("14.34") and paid[:2] == [Decimal("4.10")] * 2


def test_uma_diferenca_grande_nao_se_esconde():
    assert _paid(_line(amount=10), total=15) == [Decimal("10.00")]
    assert _paid(_line(amount=None), _line(amount=-1.2), total=15) == [None, Decimal("-1.20")]


@pytest.mark.parametrize("code,expected", [
    (EAN, EAN), ("5601234567891", ""), ("5 449000 000996", OTHER_EAN), ("96385074", "96385074"), ("123", ""), (None, ""),
])
def test_so_aceita_codigos_com_digito_de_controlo_certo(code, expected):
    assert valid_barcode(code) == expected


def test_o_peso_entra_como_uma_unidade(reader):
    reader["answer"] = _reading(_line(quantity=0.532, by_weight=True), _line(quantity=3, units_per_package=24))
    weighed, box = invoice_scan.scan([], [], []).lines
    assert (weighed.packages, weighed.units, weighed.weighed) == (1, 1, True)
    assert (box.packages, box.units, box.weighed) == (3, 24, False)
    assert ReadLine(**_line()).text  # o esquema aceita uma linha normal


# ###################################################################################
# (2) ENVIAR E LER
# ###################################################################################
def test_enviar_le_e_deixa_por_rever_sem_mexer_no_stock(admin, factory, reader):  # noqa: F811
    number = _product(factory)
    reader["answer"] = _reading(_line(product_number=number, units_per_package=6), total=12)
    answer = _send(admin, _photo(), _photo())
    assert answer.status_code == 303 and "editar=1" in answer.headers["location"]
    invoice = _one(factory, CanteenInvoice)
    assert invoice.status == "pending" and invoice.supplier_key == "nif 500145415"
    assert invoice.draft["lines"][0] | {"choice": str(number), "source": "sugestao", "units": "6", "paid": "12,00"} \
        == invoice.draft["lines"][0]
    assert len(_all(factory, CanteenInvoiceFile)) == 2
    assert not _all(factory, CanteenPurchase) and _one(factory, CanteenProduct).stock_quantity == 0
    sent = reader["asked"][0]["messages"][0]["content"]
    assert [block["type"] for block in sent] == ["image", "image", "text", "text"]
    page = admin.get(f"{URL}?tab=faturas&editar=1").text
    assert "Sugestão: confirme o artigo" in page and "RECHEIO SA" in page


def test_um_pdf_segue_como_documento(admin, factory, reader):  # noqa: F811
    assert _send(admin, b"%PDF-1.7 teste").status_code == 303
    assert reader["asked"][0]["messages"][0]["content"][0]["type"] == "document"
    page = admin.get(f"{URL}/faturas/1/paginas/1")
    assert page.content == b"%PDF-1.7 teste" and page.headers["content-type"] == "application/pdf"
    assert "no-store" in page.headers["cache-control"] and page.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("contents,message", [
    ((b"<html>",), "não é uma imagem válida"),
    ((b"%PDF-1", b"%PDF-2"), "um só PDF"),
    (tuple(b"x" for _ in range(6)), "no máximo 5"),
    ((b"%PDF-" + b"0" * (5 * 1024 * 1024),), "demasiado grande"),
])
def test_recusa_ficheiros_que_nao_servem(admin, factory, reader, contents, message):  # noqa: F811
    answer = _send(admin, *contents)
    assert answer.status_code == 422 and message in answer.text
    assert not _all(factory, CanteenInvoice) and not reader["asked"]


@pytest.mark.parametrize("values,message", [
    ({"status": 500}, "não respondeu"),
    ({"status": 401}, "pode faltar saldo"),
    ({"status": 400}, "não aceitou este ficheiro"),
    ({"status": 400, "message": "Your credit balance is too low"}, "pode faltar saldo"),
    ({"stop": "max_tokens"}, "Não consegui ler"),
    ({"stop": "refusal"}, "Não consegui ler"),
    ({"answer": {**_reading(), "lines": []}}, "Não consegui ler"),
])
def test_uma_leitura_falhada_guarda_a_fotografia_e_deixa_tentar(  # noqa: F811
        admin, factory, reader, values, message):
    good = dict(reader)
    reader.update(values)
    _send(admin)
    invoice = _one(factory, CanteenInvoice)
    assert invoice.status == "failed" and message in invoice.error and "segredo" not in invoice.error
    assert len(_all(factory, CanteenInvoiceFile)) == 1
    assert message in admin.get(f"{URL}?tab=faturas&editar=1").text
    reader.update({key: good[key] for key in ("status", "stop", "message", "answer")})
    _save(admin, {"operacao": "reler"})
    assert _one(factory, CanteenInvoice).status == "pending"


def test_um_erro_inesperado_nao_deixa_a_fatura_presa(admin, factory, reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(invoice_scan, "_ask", lambda *args: 1 / 0)
    _send(admin)
    assert _one(factory, CanteenInvoice).status == "failed"


def test_uma_leitura_atrasada_nao_escreve_por_cima_da_nova(admin, factory, reader):  # noqa: F811
    _send(admin)
    with factory() as session:
        invoice = invoices.restart_reading(session, IGREJA, 1)
        session.commit()
        old, current = (invoice.id, invoice.attempt - 1), (invoice.id, invoice.attempt)
    invoices.read_invoice(factory, *old)
    assert _one(factory, CanteenInvoice).status == "reading"
    assert admin.get(f"{URL}/faturas/1/estado").json() == {"state": "reading"}
    assert _save(admin, _form(("1", "1"))).status_code == 422
    invoices.read_invoice(factory, *current)
    assert admin.get(f"{URL}/faturas/1/estado").json() == {"state": "pending"}


def test_uma_leitura_parada_conta_como_falhada(admin, factory, reader):  # noqa: F811
    _send(admin)
    with factory() as session:
        invoice = invoices.restart_reading(session, IGREJA, 1)
        invoice.read_started_at -= invoices.STALE_AFTER + timedelta(seconds=1)
        session.commit()
    assert admin.get(f"{URL}/faturas/1/estado").json() == {"state": "failed"}
    assert "parou a meio" in admin.get(f"{URL}?tab=faturas&editar=1").text


# ###################################################################################
# (3) REGISTAR
# ###################################################################################
def test_registar_entra_no_stock_e_lembra_se_do_artigo(admin, factory, reader):  # noqa: F811
    number = _product(factory)
    _send(admin)
    answer = _save(admin, _form((number, "12", {"quantidade": "2", "unidades": "6"}), ("ignorar", "-0,50")))
    assert answer.status_code == 303 and "Compra+1+registada" in answer.headers["location"]
    product, invoice = _one(factory, CanteenProduct), _one(factory, CanteenInvoice)
    assert (product.stock_quantity, product.average_cost) == (12, Decimal("1.0000"))
    assert invoice.status == "done" and invoice.purchase_id == _one(factory, CanteenPurchase).id
    assert _one(factory, CanteenInvoiceAlias).units_per_package == 6
    assert "/faturas/1/paginas/1" in admin.get(f"{URL}?tab=compras&editar=1").text
    # A seguinte ja vem com o artigo, as unidades e o nome do fornecedor que a pessoa confirmou.
    reader["answer"] = _reading(_line(text="Coca-Cola 33cl"), invoice_number="FT 1/23")
    _send(admin)
    with factory() as session:
        draft = invoices.get_invoice(session, IGREJA, 2).draft
    assert draft["supplier"] == "Recheio"
    assert draft["lines"][0] | {"choice": str(number), "source": "memoria", "units": "6"} == draft["lines"][0]


def test_registar_duas_vezes_so_grava_uma(admin, factory, reader):  # noqa: F811
    number = _product(factory)
    _send(admin)
    assert _save(admin, _form((number, "12"))).status_code == 303
    second = _save(admin, _form((number, "12"), fatura="outra"))
    assert second.status_code == 422 and "já foi registada" in second.text
    assert len(_all(factory, CanteenPurchase)) == 1 and _one(factory, CanteenProduct).stock_quantity == 1


def test_artigo_novo_cria_se_com_a_compra_ou_nao_se_cria(admin, factory, reader):  # noqa: F811
    _send(admin)
    new = {"nome": "BOLO DE ARROZ", "codigo": EAN, "preco": "1,20"}
    answer = _save(admin, _form(("novo", "3", new), ("", "2", {"texto": "GUARDANAPOS"})))
    assert answer.status_code == 422 and "Linha 2, GUARDANAPOS: escolha o artigo" in answer.text
    assert "BOLO DE ARROZ" in answer.text and not _all(factory, CanteenProduct)
    without_code = _save(admin, _form(("novo", "3", {**new, "codigo": ""})))
    assert "Linha 1, COCA COLA 33CL: Indique o código de barras" in without_code.text
    assert _save(admin, _form(("novo", "3", new))).status_code == 303
    product = _one(factory, CanteenProduct)
    assert (product.title, product.barcode, product.stock_quantity) == ("Bolo de arroz", EAN, 1)


def test_materia_prima_nova_nao_precisa_de_preco(admin, factory, reader):  # noqa: F811
    _send(admin)
    new = {"nome": "Farinha", "codigo": EAN, "vende": "nao"}
    assert _save(admin, _form(("novo", "3", new))).status_code == 303
    assert _one(factory, CanteenProduct).is_final is False


def test_linha_oferecida_entra_a_zero_mas_sem_valor_nao(admin, factory, reader):  # noqa: F811
    number = _product(factory)
    _send(admin)
    missing = _save(admin, _form((number, "")))
    assert missing.status_code == 422 and "Linha 1, Coca-cola: indique o valor pago" in missing.text
    assert _save(admin, _form((number, "12"), (number, "0,00"))).status_code == 303
    assert [line.total for line in _all(factory, CanteenPurchaseLine)] == [Decimal("12.00"), Decimal("0.00")]
    assert _one(factory, CanteenProduct).average_cost == Decimal("6.0000")


def test_tudo_ignorado_nao_e_uma_compra(admin, factory, reader):  # noqa: F811
    _send(admin)
    assert "Nenhuma linha entra no stock" in _save(admin, _form(("ignorar", "3"))).text


def test_avisa_logo_que_a_fatura_ja_esta_registada(admin, factory, reader):  # noqa: F811
    number = _product(factory)
    _send(admin)
    _save(admin, _form((number, "12")))
    _send(admin)
    assert "já está na compra 1" in admin.get(f"{URL}?tab=faturas&editar=2").text
    assert _save(admin, _form((number, "12")), 2).status_code == 422


def test_anular_a_compra_devolve_a_fatura_por_rever(admin, factory, reader):  # noqa: F811
    number = _product(factory)
    _send(admin)
    _save(admin, _form((number, "12", {"quantidade": "3"})))
    answer = admin.post(
        f"{URL}?tab=compras&editar=1", data={"operacao": "anular", "motivo": "Engano"}, headers=ORIGIN,
        follow_redirects=False)
    assert "voltou+a+Faturas" in answer.headers["location"]
    invoice = _one(factory, CanteenInvoice)
    assert invoice.status == "pending" and invoice.draft["lines"][0]["packages"] == "3"
    assert _save(admin, _form((number, "12", {"quantidade": "2"}))).status_code == 303
    assert _one(factory, CanteenProduct).stock_quantity == 2


def test_anular_uma_compra_sem_fatura_continua_igual(factory):  # noqa: F811
    from appgenesis.modules.canteen.purchases import LineInput, register_purchase

    number = _product(factory)
    with factory() as session:
        register_purchase(
            session, IGREJA, HeaderInput("Recheio", "2026-12-20"), [LineInput(number, "1", "", "2")], WHO)
        assert void_purchase(session, IGREJA, 1, "Engano", WHO) == []
        with pytest.raises(CatalogError, match="valor pago"):
            register_purchase(
                session, IGREJA, HeaderInput("Recheio", "2026-12-20"), [LineInput(number, "1", "", "0")], WHO)


# ###################################################################################
# (4) ACESSO
# ###################################################################################
def test_descartar_apaga_os_ficheiros(admin, factory, reader):  # noqa: F811
    _send(admin)
    assert _save(admin, {"operacao": "descartar"}).status_code == 303
    assert not _all(factory, CanteenInvoice) and not _all(factory, CanteenInvoiceFile)
    assert admin.get(f"{URL}/faturas/1/estado").json() == {"state": "gone"}


def test_uma_fatura_registada_nao_se_descarta(admin, factory, reader):  # noqa: F811
    number = _product(factory)
    _send(admin)
    _save(admin, _form((number, "12")))
    assert "error=" in _save(admin, {"operacao": "descartar"}).headers["location"]
    assert len(_all(factory, CanteenInvoiceFile)) == 1


@pytest.mark.parametrize("user_id,entity_id", [(VENDEDOR, IGREJA), (DE_OUTRA, OUTRA)])
def test_sem_compras_nao_ve_nem_envia(admin, factory, reader, user_id, entity_id):  # noqa: F811
    _send(admin)
    enter(admin, user_id, entity_id)
    assert admin.get(f"{URL}/faturas/1/paginas/1").status_code == 403
    assert admin.get(f"{URL}/faturas/1/estado").status_code == 403
    assert _send(admin).status_code == 403
    assert _save(admin, {"operacao": "descartar"}).status_code == 403
    assert len(_all(factory, CanteenInvoice)) == 1


def test_a_fatura_de_outra_entidade_nao_existe_aqui(factory, reader):  # noqa: F811
    with factory() as session:
        invoices.create_invoice(session, IGREJA, [_photo()], WHO)
        with pytest.raises(CatalogError, match="já não existe"):
            invoices.get_invoice(session, OUTRA, 1)


def test_o_ecra_abre_sem_faturas(admin):
    page = admin.get(f"{URL}?tab=faturas")
    assert page.status_code == 200 and "Sem faturas por rever" in page.text
    assert not re.search("placeholder=", page.text.split('id="menu-tabs-card"')[1])
