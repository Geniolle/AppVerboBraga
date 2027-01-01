"""Mercadorias, etapa 2: produtos, categorias, motivos e definicoes. docs/specs/mercadorias-v1.md"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from appgenesis.config.settings import settings
from appgenesis.models import SuppliesList, SuppliesProduct, SuppliesSettings
from appgenesis.modules.bookstore import covers
from appgenesis.modules.supplies import catalog as service

from test_mercadorias_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, PROFILES, VENDEDOR, _document, _line, _list_id, _product, client, factory,
)

URL = "/mercadorias/produtos"
ORIGIN = {"Origin": "http://testserver"}


def _enter(client, user_id=ADMIN):
    client.get(f"/test-login/{user_id}/{IGREJA}")
    return client


def _post(client, query="", files=None, **data):
    return client.post(f"{URL}?{query}", data=data, files=files, headers=ORIGIN)


def _photo():
    content = BytesIO()
    Image.new("RGB", (40, 30), "red").save(content, "PNG")
    return {"foto": ("foto.png", content.getvalue(), "image/png")}


@pytest.fixture()
def category(factory):
    with factory() as session:
        return str(_list_id(session, "category"))


def _only(factory, number=1):
    with factory() as session:
        return session.scalar(select(SuppliesProduct).where(SuppliesProduct.number == number))


# ###################################################################################
# (1) PRODUTOS
# ###################################################################################
def test_cria_edita_inativa_e_elimina(client, factory, category):
    _enter(client)
    response = _post(client, "tab=produtos", nome="  Arroz   1 kg ", categoria=category, stock_minimo="5")
    assert response.status_code == 303 and "success" in response.headers["location"]
    row = _only(factory)
    assert (row.name, row.name_key, row.min_stock, row.stock_quantity) == ("Arroz 1 kg", "arroz 1 kg", 5, 0)
    page = client.get(f"{URL}?editar=1").text
    assert "Arroz 1 kg" in page and "Sem stock" in page and "Produtos ativos" in page

    assert _post(client, "tab=produtos&editar=1", operacao="eliminar").headers["location"].count("error")
    assert _post(client, "tab=produtos&editar=1", nome="Arroz 2 kg", categoria=category, estado="inativo").status_code == 303
    assert (_only(factory).name, _only(factory).is_active) == ("Arroz 2 kg", False)
    assert "success" in _post(client, "tab=produtos&editar=1", operacao="eliminar").headers["location"]
    assert _only(factory) is None


@pytest.mark.parametrize("data,message", [
    ({"nome": ""}, "Indique o nome."),
    ({"nome": "CAFÉ "}, "Café já existe."),
    ({"nome": "cafe"}, "Café já existe."),
    ({"categoria": ""}, "Escolha a categoria."),
    ({"categoria": "99999"}, "Escolha a categoria."),
    ({"stock_minimo": "-1"}, "O stock mínimo tem de ser"),
    ({"stock_minimo": "1,5"}, "O stock mínimo tem de ser"),
])
def test_recusa_e_devolve_o_que_se_escreveu(client, factory, category, data, message):
    with factory() as session:
        _product(session, name_key="cafe").name = "Café"
        session.commit()
    response = _post(_enter(client), "tab=produtos", **{"nome": "Açúcar novo", "categoria": category, **data})
    assert response.status_code == 422 and message in response.text
    if "nome" not in data:
        assert "Açúcar novo" in response.text
    assert _only(factory, 2) is None


def test_o_motivo_de_saida_nao_serve_de_categoria(client, factory):
    with factory() as session:
        reason = str(_list_id(session, "exit_reason"))
    assert _post(_enter(client), "tab=produtos", nome="Sal", categoria=reason).status_code == 422


def test_categoria_inativa_so_fica_em_quem_ja_a_tem(client, factory, category):
    with factory() as session:
        _product(session)
        session.get(SuppliesList, int(category)).is_active = False
        session.commit()
    _enter(client)
    assert _post(client, "tab=produtos", nome="Sal", categoria=category).status_code == 422
    assert _post(client, "tab=produtos&editar=1", nome="Arroz", categoria=category).status_code == 303


def test_com_stock_nao_se_inativa_e_com_movimentos_nao_se_elimina(client, factory, category):
    with factory() as session:
        product = _product(session)
        _line(session, _document(session, "entry", origin="donation"), product, "entry", 3)
        product.stock_quantity = 3
        session.commit()
    _enter(client)
    response = _post(client, "tab=produtos&editar=1", nome="Arroz", categoria=category, estado="inativo")
    assert response.status_code == 422 and "ainda tem 3 em stock" in response.text
    with factory() as session:
        row = session.scalars(select(SuppliesProduct)).one()
        row.stock_quantity, row.is_active = 0, False
        session.commit()
    assert "error" in _post(client, "tab=produtos&editar=1", operacao="eliminar").headers["location"]
    assert _only(factory) is not None


@pytest.mark.parametrize("stock,minimum,label", [(0, 0, "Sem stock"), (4, 5, "Repor"), (5, 5, "Disponível")])
def test_disponibilidade(client, factory, stock, minimum, label):
    with factory() as session:
        _product(session, stock_quantity=stock, min_stock=minimum)
        session.commit()
    assert f">{label}</span>" in _enter(client).get(URL).text


def test_foto_grava_troca_e_retira(client, factory, category, tmp_path, monkeypatch):
    monkeypatch.setattr(covers, "settings", replace(settings, BOOKSTORE_COVERS_DIR=tmp_path))
    _enter(client)
    data = {"nome": "Arroz", "categoria": category}
    assert _post(client, "tab=produtos", files=_photo(), **data).status_code == 303
    first = _only(factory).image_path
    assert [path.name for path in tmp_path.iterdir()] == [first.rsplit("/", 1)[1]]
    _post(client, "tab=produtos&editar=1", files=_photo(), **data)
    assert _only(factory).image_path != first and len(list(tmp_path.iterdir())) == 1
    bad = {"foto": ("foto.png", b"nao e imagem", "image/png")}
    assert _post(client, "tab=produtos&editar=1", files=bad, **data).status_code == 422
    assert len(list(tmp_path.iterdir())) == 1
    _post(client, "tab=produtos&editar=1", retirar_foto="1", **data)
    assert _only(factory).image_path is None and not list(tmp_path.iterdir())


# ###################################################################################
# (2) LISTAS E DEFINICOES
# ###################################################################################
@pytest.mark.parametrize("tab,kind", [("categorias", "category"), ("motivos", "exit_reason")])
def test_listas(client, factory, tab, kind):
    _enter(client)
    assert _post(client, f"tab={tab}", nome="Higiene").status_code == 303
    assert "já existe" in _post(client, f"tab={tab}", nome="HIGIENE").text
    with factory() as session:
        key = session.scalar(select(SuppliesList.id).where(SuppliesList.kind == kind, SuppliesList.name == "Higiene"))
    other = "motivos" if tab == "categorias" else "categorias"
    assert _post(client, f"tab={other}&editar={key}", nome="Outro").headers["location"].count("error")
    assert "error" in _post(client, f"tab={tab}&editar={key}", operacao="eliminar").headers["location"]
    _post(client, f"tab={tab}&editar={key}", nome="Higiene", estado="inativo")
    assert "success" in _post(client, f"tab={tab}&editar={key}", operacao="eliminar").headers["location"]


def test_categoria_usada_nao_se_elimina(client, factory, category):
    with factory() as session:
        _product(session)
        session.get(SuppliesList, int(category)).is_active = False
        session.commit()
    assert "error" in _post(
        _enter(client), f"tab=categorias&editar={category}", operacao="eliminar").headers["location"]


@pytest.mark.parametrize("days,status", [("45", 303), ("0", 303), ("", 422), ("366", 422), ("dez", 422)])
def test_dias_de_aviso(client, factory, days, status):
    assert _post(_enter(client), "tab=definicoes", dias_aviso=days).status_code == status
    with factory() as session:
        assert session.get(SuppliesSettings, IGREJA).expiry_warning_days == (int(days) if status == 303 else 30)


# ###################################################################################
# (3) ACESSO
# ###################################################################################
def test_so_com_exibir_ve_e_nao_grava(client, factory, category, monkeypatch):
    monkeypatch.setitem(PROFILES[0], "menu_origin", "mercadorias_produtos")
    monkeypatch.setitem(PROFILES[0], "authorization_level", "v2:exibir")
    with factory() as session:
        _product(session, is_active=False)
        session.commit()
    _enter(client, VENDEDOR)
    page = client.get(f"{URL}?editar=1").text
    assert "arroz 1 kg" in page and ">Guardar<" not in page and ">Eliminar<" not in page and "Criar produto" not in page
    for query, data in (
        ("tab=produtos", {"nome": "Sal", "categoria": category}),
        ("tab=produtos&editar=1", {"nome": "Sal", "categoria": category}),
        ("tab=produtos&editar=1", {"operacao": "eliminar"}),
        ("tab=definicoes", {"dias_aviso": "5"}),
    ):
        assert _post(client, query, **data).status_code == 403
    assert _only(factory).name == "arroz 1 kg"


def test_cada_entidade_tem_os_seus_produtos(factory):
    with factory() as session:
        _product(session)
        session.commit()
        assert service.list_products(session, OUTRA) == []
        with pytest.raises(service.CatalogError):
            service.get_product(session, OUTRA, 1)
