import importlib.util
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from appgenesis.app import create_app
from appgenesis.routes import landing

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("eventos_do_mes", RAIZ / "scripts/agenda/eventos_do_mes.py")
eventos_do_mes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eventos_do_mes)

CABECALHO = ["TIPO DE AGENDAMENTO", "TÍTULO DA AGENDA", "ORGANIZADOR", "DATA DO AGENDAMENTO",
             "HORA DE INÍCIO", "DATA FIM", "HORA DE FIM"]


def test_proxima_data_usa_organizador_e_tipo_evento_e_ignora_passado_e_outros():
    hoje = date(2026, 12, 9)
    linhas = [
        CABECALHO,
        ["EVENTO", "Centro de cura", "D. CENTRO DE CURA", "10/11/2026", "19:00:00", "12/11/2026", "22:00:00"],
        ["REUNIÃO", "Centro de cura", "D. CENTRO DE CURA", "15/02/2027", "20:00:00", "18/02/2027", "22:00:00"],
        ["REUNIÃO", "Preparação", "D. CENTRO DE CURA", "20/12/2026", "18:00:00", "20/12/2026", "19:00:00"],
        ["EVENTO", "Wiliam", "D. CENTRODECURA", "13/02/2027", "17:00:00", "13/02/2027", "19:00:00"],
        ["EVENTO", "Culto", "D. JOVENS", "12/12/2026", "20:30:00", "12/12/2026", "22:00:00"],
    ]

    resultado = eventos_do_mes.proximas_por_organizador(linhas, hoje)

    assert resultado == {"D.CENTRODECURA": {
        "data": "2027-02-13", "data_fim": "2027-02-13", "hora_inicio": "17:00", "hora_fim": "19:00",
    }}


@pytest.fixture
def agenda(tmp_path, monkeypatch):
    def escrever(proximas):
        ficheiro = tmp_path / "eventos.json"
        ficheiro.write_text(json.dumps({"atualizado_em": "x", "eventos": [],
                                        "proximas_por_organizador": proximas}), encoding="utf-8")
        monkeypatch.setenv("AGENDA_OUTPUT_FILE", str(ficheiro))
        monkeypatch.setitem(landing._cache, "mtime", None)
    return escrever


def test_pagina_centro_de_cura_mostra_proxima_edicao(agenda):
    inicio = datetime.now(ZoneInfo("Europe/Lisbon")).date() + timedelta(days=3)
    fim = inicio + timedelta(days=2)
    agenda({"D.CENTRODECURA": {"data": inicio.isoformat(), "data_fim": fim.isoformat(),
                               "hora_inicio": "20:00", "hora_fim": "22:00"}})

    html = TestClient(create_app()).get("/departamentos/centro-de-cura").text

    assert "Próxima edição" in html
    assert f'datetime="{inicio.isoformat()}"' in html
    assert "20:00–22:00" in html


def test_pagina_sem_data_futura_nao_mostra_bloco(agenda):
    ontem = datetime.now(ZoneInfo("Europe/Lisbon")).date() - timedelta(days=1)
    agenda({"D.CENTRODECURA": {"data": ontem.isoformat(), "data_fim": ontem.isoformat(),
                               "hora_inicio": "20:00", "hora_fim": "22:00"}})

    html = TestClient(create_app()).get("/departamentos/centro-de-cura").text

    assert "Próxima edição" not in html


def test_formato_intervalo_no_mesmo_mes(agenda):
    agenda({"D.CENTRODECURA": {"data": "2099-02-15", "data_fim": "2099-02-18",
                               "hora_inicio": "20:00", "hora_fim": "22:00"}})

    assert landing._proxima_data("D.CENTRODECURA") == {
        "iso": "2099-02-15", "dia": 15, "mes": "FEV", "texto": "15 a 18 de fevereiro · 20:00–22:00",
    }


def test_timer_grava_no_volume_que_a_app_le():
    """O serviço systemd tem de escrever no volume montado em /app/static/agenda (app_agenda_prod)."""
    unidade = (RAIZ / "scripts/agenda/agenda-eventos.service").read_text(encoding="utf-8")
    compose = (RAIZ / "docker-compose.prod.yml").read_text(encoding="utf-8")

    # O compose chama-lhe agenda_prod; o Docker prefixa o nome do projeto (app_).
    assert "agenda_prod:/app/static/agenda" in compose.replace(" ", "")
    assert "AGENDA_OUTPUT_FILE=/var/lib/docker/volumes/app_agenda_prod/_data/eventos.json" in unidade
