"""Mercadorias, etapa 3: entradas, saidas, inventario e anulacao. docs/specs/mercadorias-v1.md"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from appgenesis.models import Department, SuppliesDocument, SuppliesList, SuppliesMovement, SuppliesProduct
from appgenesis.modules.supplies import stock as service
from appgenesis.modules.supplies.catalog import CatalogError

from test_mercadorias_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, PROFILES, VENDEDOR, _department, _list_id, _product, client, factory,
)

URL = "/mercadorias/movimentos"
ORIGIN = {"Origin": "http://testserver"}
TODAY = service.today().isoformat()


@pytest.fixture()
def ids(client, factory):
    """Dois produtos sem stock, um motivo e um departamento. Entra como administrador."""
    with factory() as session:
        _product(session, number=1, name_key="arroz").name = "Arroz"
        _product(session, number=2, name_key="massa").name = "Massa"
        department = _department(session)
        department.is_active = True
        session.commit()
        found = {"motivo": str(_list_id(session, "exit_reason")), "departamento": str(department.id)}
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    return found


def _post(client, query, **data):
    return client.post(f"{URL}?{query}", data={"pedido": uuid4().hex, **data}, headers=ORIGIN)


def _enter(client, lines, **data):
    return _post(client, "tab=entradas", **{
        "origem": "donation", "data": TODAY, "produto": [str(line[0]) for line in lines],
        "quantidade": [str(line[1]) for line in lines],
        "validade": [line[2] if len(line) > 2 else "" for line in lines], **data})


def _leave(client, ids, lines, **data):
    return _post(client, "tab=saidas", **{
        **ids, "data": TODAY, "produto": [str(line[0]) for line in lines],
        "quantidade": [str(line[1]) for line in lines], **data})


def _count(client, lines, **data):
    return _post(client, "tab=inventario", **{
        "motivo": "Contagem", "produto": [str(line[0]) for line in lines], "visto": [str(line[1]) for line in lines],
        "contado": [str(line[2]) for line in lines], **data})


def _stock(factory):
    """O stock por nome. Confirma tambem que e sempre a soma dos movimentos."""
    with factory() as session:
        assert service.stock_differences(session, IGREJA) == []
        return dict(session.execute(select(SuppliesProduct.name, SuppliesProduct.stock_quantity)).all())


def _documents(factory):
    with factory() as session:
        return session.scalar(select(func.count()).select_from(SuppliesDocument))


# ###################################################################################
# (1) ENTRADAS
# ###################################################################################
def test_entrada_com_duas_validades_do_mesmo_produto(client, factory, ids):
    response = _enter(
        client, [(1, 5, "2027-03-01"), (1, 3, "2027-06-01"), (2, 4)], origem="purchase", fornecedor="Loja", valor="12,50")
    assert response.status_code == 303 and "success" in response.headers["location"]
    assert _stock(factory) == {"Arroz": 8, "Massa": 4}
    page = client.get(f"{URL}?tab=entradas&editar=1").text
    for text in ("Entrada 1", "Compra", "Loja", "12,50", "01/03/2027", "Arroz (5), Arroz (3), Massa (4)"):
        assert text in page


def test_o_mesmo_pedido_grava_uma_vez(client, factory, ids):
    key = uuid4().hex
    assert [_enter(client, [(1, 5)], pedido=key).status_code for _ in range(2)] == [303, 303]
    assert _stock(factory)["Arroz"] == 5
    assert [_leave(client, ids, [(1, 2)], pedido=uuid4().hex).status_code] == [303]
    assert _stock(factory)["Arroz"] == 3


@pytest.mark.parametrize("lines,data,message", [
    ([(1, 5)], {"origem": ""}, "Escolha se foi compra ou doação."),
    ([(1, 5)], {"valor": "3"}, "Uma doação não tem fornecedor nem valor pago."),
    ([(1, 5)], {"fornecedor": "Loja"}, "Uma doação não tem fornecedor nem valor pago."),
    ([(1, 5)], {"data": ""}, "Indique a data."),
    ([(1, 5)], {"data": (service.today() + timedelta(days=1)).isoformat()}, "A data não pode ser no futuro."),
    ([(1, 5)], {"pedido": "x"}, "O formulário chegou incompleto."),
    ([(1, 5)], {"notas": "x" * 2001}, "Notas: no máximo"),
    ([], {}, "Junte pelo menos um produto."),
    ([("", 5)], {}, "Escolha os produtos da lista."),
    ([(99, 5)], {}, "Escolha os produtos da lista."),
    ([(1, 0)], {}, "Linha 1, Arroz"),
    ([(1, "1,5")], {}, "Linha 1, Arroz"),
    ([(1, 5), (2, -1)], {}, "Linha 2, Massa"),
    ([(1, 5, "ontem")], {}, "Indique a validade de Arroz."),
])
def test_entrada_recusada_nao_grava_nada(client, factory, ids, lines, data, message):
    response = _enter(client, lines, **data)
    assert response.status_code == 422 and message in response.text
    assert _stock(factory) == {"Arroz": 0, "Massa": 0} and _documents(factory) == 0


def test_com_erro_volta_o_que_se_escreveu(client, ids):
    page = _enter(client, [(2, "7x", "2027-05-01")], origem="purchase", fornecedor="Padaria").text
    assert 'value="7x"' in page and 'value="Padaria"' in page and 'value="2027-05-01"' in page
    assert '<option value="2" selected>' in page


def test_produto_inativo_nao_entra(client, factory, ids):
    with factory() as session:
        session.scalar(select(SuppliesProduct).where(SuppliesProduct.number == 2)).is_active = False
        session.commit()
    assert "o produto está inativo" in _enter(client, [(1, 1), (2, 1)]).text
    assert _stock(factory)["Arroz"] == 0


# ###################################################################################
# (2) SAIDAS
# ###################################################################################
def test_saida_de_varios_produtos(client, factory, ids):
    _enter(client, [(1, 5), (2, 4)])
    assert _leave(client, ids, [(1, 2), (2, 4)]).status_code == 303
    assert _stock(factory) == {"Arroz": 3, "Massa": 0}
    assert "Arroz (2), Massa (4)" in client.get(f"{URL}?tab=saidas").text


def test_sem_stock_nao_sai_nada(client, factory, ids):
    _enter(client, [(1, 5), (2, 1)])
    response = _leave(client, ids, [(1, 2), (2, 3)])
    assert response.status_code == 422 and "Massa (há 1, pediu 3)" in response.text
    assert _stock(factory) == {"Arroz": 5, "Massa": 1}


@pytest.mark.parametrize("data,message", [
    ({"motivo": ""}, "Escolha o motivo."),
    ({"departamento": ""}, "Escolha o departamento."),
    ({"departamento": "99999"}, "Escolha o departamento."),
    ({"produto": ["1", "1"], "quantidade": ["1", "1"]}, "aparece duas vezes"),
])
def test_saida_recusada(client, factory, ids, data, message):
    _enter(client, [(1, 5)])
    response = _leave(client, ids, [(1, 1)], **data)
    assert response.status_code == 422 and message in response.text
    assert _stock(factory)["Arroz"] == 5


@pytest.mark.parametrize("model,key", [(SuppliesList, "motivo"), (Department, "departamento")])
def test_motivo_ou_departamento_inativo_nao_serve(client, factory, ids, model, key):
    _enter(client, [(1, 5)])
    with factory() as session:
        session.get(model, int(ids[key])).is_active = False
        session.commit()
    assert _leave(client, ids, [(1, 1)]).status_code == 422


# ###################################################################################
# (3) INVENTARIO
# ###################################################################################
def test_inventario_acerta_para_cima_e_para_baixo(client, factory, ids):
    _enter(client, [(1, 5)])
    response = _count(client, [(1, 5, 2), (2, 0, 6)])
    assert response.status_code == 303 and "2+produtos+acertados" in response.headers["location"]
    assert _stock(factory) == {"Arroz": 2, "Massa": 6}
    assert "Arroz (−3), Massa (+6)" in client.get(f"{URL}?tab=inventario").text


def test_contagem_igual_ao_stock_nao_cria_registo(client, factory, ids):
    assert _count(client, [(1, 0, 0)]).status_code == 303
    assert _documents(factory) == 0


def test_se_o_stock_mudou_conta_se_outra_vez(client, factory, ids):
    _enter(client, [(1, 5)])
    response = _count(client, [(1, 0, 3)])
    assert response.status_code == 422 and "Conte outra vez: Arroz (agora 5)" in response.text
    assert _stock(factory)["Arroz"] == 5


def test_inventario_pede_motivo_e_guarda_a_contagem_no_ecra(client, factory, ids):
    response = _count(client, [(1, 0, 3)], motivo="")
    assert response.status_code == 422 and 'name="contado"' in response.text and 'value="3"' in response.text
    assert _count(client, [(1, 0, "")]).status_code == 422
    assert _stock(factory)["Arroz"] == 0


# ###################################################################################
# (4) ANULACAO
# ###################################################################################
def test_anular_repoe_e_fica_no_historico(client, factory, ids):
    _enter(client, [(1, 5, "2027-03-01")])
    _leave(client, ids, [(1, 2)])
    assert "error" in _post(client, "tab=saidas&editar=2", operacao="anular", motivo="").headers["location"]
    response = _post(client, "tab=saidas&editar=2", operacao="anular", motivo="Engano")
    assert "success" in response.headers["location"] and _stock(factory)["Arroz"] == 5
    page = client.get(f"{URL}?tab=saidas&editar=2").text
    assert "Engano" in page and "Anulada" in page and "Anular saída" not in page
    assert "error" in _post(client, "tab=saidas&editar=2", operacao="anular", motivo="Outra vez").headers["location"]
    assert _stock(factory)["Arroz"] == 5
    assert "Anulação" in client.get(f"{URL}?tab=historico&produto=1").text
    assert "Sem movimentos." in client.get(f"{URL}?tab=historico&produto=2").text


def test_anular_entrada_ja_gasta_e_recusado(client, factory, ids):
    _enter(client, [(1, 3), (1, 2)])
    _leave(client, ids, [(1, 4)])
    response = _post(client, "tab=entradas&editar=1", operacao="anular", motivo="Engano")
    assert "error" in response.headers["location"] and _stock(factory)["Arroz"] == 1


def test_anular_contagem(client, factory, ids):
    _count(client, [(1, 0, 6)])
    assert "success" in _post(
        client, "tab=inventario&editar=1", operacao="anular", motivo="Mal contado").headers["location"]
    assert _stock(factory)["Arroz"] == 0


# ###################################################################################
# (5) ACESSO
# ###################################################################################
@pytest.mark.parametrize("level,entry,count,void", [
    ("v2:exibir", 403, 403, 403), ("v2:exibir,criar", 303, 403, 403), ("v2:exibir,editar", 403, 303, 403),
    ("v2:exibir,eliminar", 403, 403, 303),
])
def test_cada_acao_pede_a_sua_permissao(client, factory, ids, monkeypatch, level, entry, count, void):
    _enter(client, [(1, 5)])
    monkeypatch.setitem(PROFILES[0], "menu_origin", "mercadorias_movimentos")
    monkeypatch.setitem(PROFILES[0], "authorization_level", level)
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    assert client.get(URL).status_code == 200
    assert _enter(client, [(2, 1)]).status_code == entry
    assert _count(client, [(2, 1 if entry == 303 else 0, 4)]).status_code == count
    assert _post(client, "tab=entradas&editar=1", operacao="anular", motivo="Engano").status_code == void


@pytest.mark.parametrize("query,data,status", [
    ("tab=outro", {}, 404), ("tab=historico", {}, 404), ("tab=entradas", {"operacao": "anular"}, 404),
    ("tab=entradas", {"operacao": "apagar"}, 404), ("tab=entradas", {"produto": ["1"], "quantidade": []}, 400),
])
def test_pedidos_estranhos(client, ids, query, data, status):
    assert _post(client, query, **data).status_code == status


# ###################################################################################
# (6) DUAS PESSOAS AO MESMO TEMPO: SO EM POSTGRES, O SQLITE NAO TEM BLOQUEIOS POR LINHA
# ###################################################################################
@pytest.mark.skipif(
    not os.environ.get("CANTINA_TEST_DATABASE_URL"), reason="Precisa de Postgres: CANTINA_TEST_DATABASE_URL.")
def test_saidas_ao_mesmo_tempo_nunca_passam_do_stock(client, factory, ids):
    _enter(client, [(1, 5), (2, 5)])
    actor = service.Actor(ADMIN, "Teste")

    def leave(order):
        with factory() as session:
            try:
                service.register_exit(
                    session, IGREJA, uuid4().hex, service.ExitInput(ids["motivo"], ids["departamento"], TODAY),
                    [service.LineInput(number, "1") for number in order], actor)
                session.commit()
                return True
            except CatalogError:
                session.rollback()
                return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(leave, [(1, 2), (2, 1)] * 4)) == 5
    assert _stock(factory) == {"Arroz": 0, "Massa": 0}
    with factory() as session:
        numbers = session.scalars(select(SuppliesDocument.number).where(SuppliesDocument.kind == "exit")).all()
        assert len(set(numbers)) == 5
        assert session.scalar(select(func.count()).select_from(SuppliesMovement)) == 12
