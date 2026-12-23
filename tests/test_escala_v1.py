from __future__ import annotations

from datetime import date

import pytest

from appgenesis.services.dados_organizativos import normalize_dados_empresa_config_v1
from appgenesis.services.escala_view import datas_de_culto_do_mes, rotulo_do_dia


def test_dezembro_2026_quarta_e_domingo_apresenta_as_nove_datas_esperadas():
    datas = datas_de_culto_do_mes(["quarta", "domingo"], 2026, 12)
    assert datas == [
        date(2026, 12, 2),
        date(2026, 12, 6),
        date(2026, 12, 9),
        date(2026, 12, 13),
        date(2026, 12, 16),
        date(2026, 12, 20),
        date(2026, 12, 23),
        date(2026, 12, 27),
        date(2026, 12, 30),
    ]


def test_alterar_dias_de_culto_muda_as_datas_sem_mudar_o_codigo():
    # So segundas: 2026-12-07, 14, 21 e 28.
    assert datas_de_culto_do_mes(["segunda"], 2026, 12) == [
        date(2026, 12, 7),
        date(2026, 12, 14),
        date(2026, 12, 21),
        date(2026, 12, 28),
    ]


def test_ordem_das_chaves_nao_altera_a_lista_cronologica():
    assert datas_de_culto_do_mes(["domingo", "quarta"], 2026, 12) == datas_de_culto_do_mes(
        ["quarta", "domingo"], 2026, 12
    )


def test_chaves_repetidas_ou_desconhecidas_nao_criam_datas_duplicadas():
    datas = datas_de_culto_do_mes(["quarta", "quarta", "domingo", "dia_inexistente"], 2026, 12)
    assert len(datas) == 9
    assert len(set(datas)) == len(datas)


def test_repetir_a_mesma_consulta_devolve_o_mesmo_resultado():
    primeira = datas_de_culto_do_mes(["quarta", "domingo"], 2026, 12)
    segunda = datas_de_culto_do_mes(["quarta", "domingo"], 2026, 12)
    assert primeira == segunda


def test_sem_dias_de_culto_a_lista_fica_vazia():
    assert datas_de_culto_do_mes([], 2026, 12) == []


def test_dia_oculto_na_configuracao_nao_aparece():
    config = normalize_dados_empresa_config_v1(
        {"dias": [{"chave": "quarta", "visivel": False}, {"chave": "domingo", "visivel": True}]}
    )
    datas = datas_de_culto_do_mes(["quarta", "domingo"], 2026, 12, config)
    assert {data.weekday() for data in datas} == {6}
    assert len(datas) == 4


def test_fevereiro_bissexto_usa_o_numero_real_de_dias():
    # Fevereiro de 2028 (bissexto): domingos 6, 13, 20 e 27.
    assert datas_de_culto_do_mes(["domingo"], 2028, 2) == [
        date(2028, 2, 6),
        date(2028, 2, 13),
        date(2028, 2, 20),
        date(2028, 2, 27),
    ]


def test_dezembro_fecha_no_ano_seguinte():
    assert datas_de_culto_do_mes(["quinta"], 2026, 12)[-1] == date(2026, 12, 31)


@pytest.mark.parametrize("ano, mes", [(1999, 12), (2101, 1), (2026, 0), (2026, 13)])
def test_ano_ou_mes_invalidos_sao_recusados(ano, mes):
    with pytest.raises(ValueError):
        datas_de_culto_do_mes(["domingo"], ano, mes)


def test_rotulo_do_dia_vem_da_configuracao_e_tem_fallback():
    config = normalize_dados_empresa_config_v1({"dias": [{"chave": "quarta", "rotulo": "Quarta-feira"}]})
    assert rotulo_do_dia(config, "quarta") == "Quarta-feira"
    assert rotulo_do_dia(config, "domingo") == "Domingo"
