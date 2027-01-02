"""Faturas da Cantina no app: o mesmo servico e o mesmo acesso do site. docs/specs/cantina-pos-v1.md"""

from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest

from appgenesis.models import CanteenInvoice, CanteenProduct, CanteenPurchase
from appgenesis.routes import mobile_routes
from appgenesis.services import mobile_sessions

from test_cantina_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, IGREJA, OUTRA, VENDEDOR, client, factory,
)
from test_cantina_faturas_v1 import EAN, _all, _line, _one, _photo, _product, _reading, reader  # noqa: F401 - reader

API = "/api/mobile/v1/canteen/faturas"
HEAD = {"Authorization": "Bearer x"}


@pytest.fixture()
def enter(client, factory, monkeypatch):  # noqa: F811
    """Entra no app com esta pessoa."""
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)

    def as_person(user_id=ADMIN, entity_id=IGREJA):
        actor = SimpleNamespace(
            entity_id=entity_id, entity_user_id=user_id, user_id=user_id, full_name="Teste",
            login_email=f"u{user_id}@x.pt")
        monkeypatch.setattr(mobile_sessions, "authenticate_access_token", lambda session, token: actor)
        return client

    return as_person


def _send(app, *contents):
    files = [("ficheiro", ("p.jpg", content, "image/jpeg")) for content in contents or (_photo(),)]
    return app.post(API, files=files, headers=HEAD)


def _post(app, path, **body):
    return app.post(f"{API}/{path}", json=body, headers=HEAD)


def _get(app, path=""):
    return app.get(f"{API}{path}", headers=HEAD)


def test_sem_sessao_nada_responde(client, factory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    for answer in (client.get(API), client.get(f"{API}/1/paginas/1"), client.post(f"{API}/1/registar", json={"lines": []})):
        assert answer.status_code == 401 and answer.json()["detail"]["code"] == "SESSAO_TERMINADA"


def test_enviar_rever_e_registar(enter, factory, reader):  # noqa: F811
    number = _product(factory)
    reader["answer"] = _reading(
        _line(product_number=number), _line("BOLO ARROZ", 3.6, quantity=6, clean_name="Bolo de arroz", barcode=EAN), total=15.6)
    app = enter()
    assert _get(app).json() == {"can_send": True, "max_photos": 5, "invoices": []}
    assert _send(app, _photo(), _photo()).json() == {"number": 1}
    assert _get(app, "/1/estado").json() == {"state": "pending"}
    row, = _get(app).json()["invoices"]
    assert (row["number"], row["state_label"], row["supplier"], row["total"]) == (1, "Por rever", "RECHEIO SA", "15,60")

    invoice = _get(app, "/1").json()
    assert invoice["pages"] == [1, 2] and invoice["can_save"] and invoice["can_create_products"]
    assert [product["number"] for product in invoice["products"]] == [number]
    image = _get(app, "/1/paginas/2").json()["image"]
    assert base64.b64decode(image.removeprefix("data:image/jpeg;base64,")).startswith(b"\xff\xd8")

    draft = invoice["draft"]
    first, second = draft["lines"]
    refused = _post(app, "1/registar", **draft)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "FATURA_RECUSADA"
    assert "Linha 2, BOLO ARROZ: escolha o artigo" in refused.json()["detail"]["message"]
    draft["lines"] = [first, {**second, "choice": "novo", "price": "1,20"}]
    saved = _post(app, "1/registar", **draft)
    assert saved.status_code == 200 and saved.json()["message"].startswith("Compra 1 registada")
    assert {row.title: row.stock_quantity for row in _all(factory, CanteenProduct)} == {"Coca-cola": 1, "Bolo de arroz": 6}
    assert _post(app, "1/registar", **draft).status_code == 409
    assert len(_all(factory, CanteenPurchase)) == 1
    assert _get(app).json()["invoices"] == [] and _get(app, "/1").json()["state"] == "done"


def test_uma_recusa_desfaz_o_artigo_novo(enter, factory, reader):  # noqa: F811
    app = enter()
    _send(app)
    lines = [{"choice": "novo", "paid": "1", "packages": "1", "units": "1", "name": "Sumo", "barcode": EAN, "price": "1"}]
    assert _post(app, "1/registar", supplier="", date="2026-12-20", lines=lines).status_code == 409
    assert not _all(factory, CanteenProduct)


def test_leitura_falhada_le_se_outra_vez_e_descarta_se(enter, factory, reader):  # noqa: F811
    reader["status"] = 500
    app = enter()
    _send(app)
    invoice = _get(app, "/1").json()
    assert invoice["state"] == "failed" and "não respondeu" in invoice["problem"] and invoice["draft"]["lines"] == []
    reader["status"] = 200
    assert _post(app, "1/ler").json() == {"number": 1}
    assert _one(factory, CanteenInvoice).status == "pending"
    assert _post(app, "1/descartar").json() == {"message": "Fatura descartada."}
    assert _get(app, "/1").status_code == 409 and not _all(factory, CanteenInvoice)


def test_um_pdf_ve_se_no_site(enter, factory, reader):  # noqa: F811
    app = enter()
    assert _send(app, b"%PDF-1.7 teste").status_code == 200
    assert _get(app, "/1/paginas/1").json() == {"image": ""}
    assert _send(app, b"<html>").status_code == 409


@pytest.mark.parametrize("user_id,entity_id", [(VENDEDOR, IGREJA), (DE_OUTRA, OUTRA)])
def test_sem_compras_nao_entra(enter, factory, reader, user_id, entity_id):  # noqa: F811
    _send(enter())
    app = enter(user_id, entity_id)
    for answer in (_get(app), _get(app, "/1"), _get(app, "/1/estado"), _get(app, "/1/paginas/1"), _send(app),
                   _post(app, "1/ler"), _post(app, "1/descartar"), _post(app, "1/registar", lines=[])):
        assert answer.status_code == 403
    assert len(_all(factory, CanteenInvoice)) == 1
